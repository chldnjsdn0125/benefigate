"""Gemini 연동: (1) 대화 → 프로필 JSON 추출  (2) 범주형/수동 조건 판정  (3) 결과 설명  (4) SNS 캡처 검증.

연속형 비교는 절대 LLM에 맡기지 않는다 (engine.py의 Python 조건문).
GEMINI_API_KEY가 없거나 호출이 실패하면 rule_extract / 규칙 판정으로 폴백한다.
"""
from __future__ import annotations

import base64
import json
import logging
import os
from typing import Literal, Optional

from pydantic import BaseModel, Field

from . import rule_extract
from .fields import ACTIVITIES, FIELDS, REGIONS

log = logging.getLogger(__name__)
from . import gemini  # noqa: E402

MODEL = gemini.MODEL
USE_LLM = gemini.available() and os.environ.get("BENEFIT_MODE", "llm") != "rule"


def mode() -> str:
    return "llm" if USE_LLM else "rule"


# ---------- (1) 프로필 추출 ----------

class ProfileUpdate(BaseModel):
    age: Optional[int] = Field(None, description="만 나이")
    housing_type: Optional[Literal["자가", "전세", "월세", "기숙사", "부모님집", "기타"]] = None
    region: Optional[Literal.__getitem__(tuple(REGIONS))] = Field(None, description="주민등록상 거주 시·도 (약칭)")
    living_with: Optional[Literal["혼자 거주", "부모님과 거주", "배우자와 거주", "기타"]] = Field(None, description="현재 함께 사는 사람")
    activities: Optional[list[Literal.__getitem__(tuple(ACTIVITIES))]] = Field(
        None, description="현재 활동(여러 개 가능). 예: 대학생이면서 알바 → ['대학생', '아르바이트']")
    birth_year: Optional[int] = Field(None, description="출생 연도 (말한 경우만)")
    birth_month: Optional[int] = Field(None, description="출생 월 (말한 경우만)")
    living_with_parents: Optional[bool] = Field(None, description="부모와 같이 살면 true, 따로 살면 false")
    employment_status: Optional[Literal["재직", "구직", "자영업", "학생", "기타"]] = Field(
        None, description="알바·계약직 포함 일하는 중이면 재직(연봉·월급을 말하면 재직), 취업준비·퇴사 후 구직 중이면 구직")
    monthly_income: Optional[int] = Field(None, description="본인 세전 월 소득(만원). 연봉이면 12로 나눔. 소득 없으면 0")
    deposit: Optional[int] = Field(None, description="임차보증금(만원). 1억=10000")
    monthly_rent: Optional[int] = Field(None, description="월세(만원)")
    is_homeless: Optional[bool] = Field(None, description="본인·세대원 명의 주택이 없으면 true")
    is_household_head: Optional[bool] = Field(None, description="세대주(예비 세대주 포함)면 true")
    household_size: Optional[int] = Field(None, description="현재 같이 사는 인원(본인 포함)")
    parent_monthly_income: Optional[int] = Field(None, description="부모님 가구 월 소득(만원)")
    parent_household_size: Optional[int] = Field(None, description="본인+부모 원가구 인원")
    assets: Optional[int] = Field(None, description="보증금·예적금·차량 등 재산 합계(만원)")
    unknown_fields: list[str] = Field(default_factory=list, description="사용자가 '모른다'고 답한 필드 키")
    wants_result: bool = Field(False, description="사용자가 지금 바로 결과를 보여달라고 했으면 true")
    facts: list[str] = Field(default_factory=list, description="위 필드에 없지만 자격 판단에 쓸 만한 사실 (짧은 한국어)")


EXTRACT_SYSTEM = """너는 정부 혜택 자격 판정 서비스의 정보 추출기야.
사용자의 최신 메시지에서 프로필 필드 값을 뽑아 JSON으로만 답해.
규칙:
- 메시지에 명시되었거나 직전 질문에 대한 답으로 분명한 값만 채우고, 추측하지 말고 나머지는 null.
- 금액은 모두 '만원' 단위 정수. 예: '1억 2천' → 12000, '50만원' → 50, '연봉 3600' → monthly_income 300.
- 직전에 서비스가 물어본 필드(pending)에 대한 짧은 답(예: '27', '없어요', '네')은 그 필드의 값으로 해석해.
  - is_homeless 질문은 '명의로 된 집이 있나요?' 이므로 '없어요' → true.
- '모르겠어요/모름'이면 해당 pending 필드 키를 unknown_fields에 넣어.
- 기초생활수급·차상위, 결혼, 병역, 학교 재학 여부 등 판정에 영향을 줄 만한 사실은 facts에 짧게 적어.
- 이름·주민등록번호·전화번호·상세 주소 등 혜택 판정에 필요 없는 개인정보는 절대 추출하지 마 (facts에도 쓰지 마).
- 말하지 않은 값을 추정해서 채우지 마."""


def extract(message: str, pending: list[str], profile: dict) -> dict:
    if not USE_LLM:
        return rule_extract.extract(message, pending)
    pending_q = [{"field": f, "question": FIELDS[f]["question"]} for f in pending]
    user = (f"현재까지 프로필: {json.dumps(profile, ensure_ascii=False)}\n"
            f"직전 질문(pending): {json.dumps(pending_q, ensure_ascii=False)}\n"
            f"사용자 메시지: {message}")
    try:
        out = gemini.generate(EXTRACT_SYSTEM, [user], ProfileUpdate, temperature=0, timeout_s=10).model_dump()
    except Exception as e:  # noqa: BLE001 — 데모 중단 방지: 규칙 기반으로 폴백
        log.warning("LLM extract failed, falling back to rules: %s", e)
        return rule_extract.extract(message, pending)
    by, bm = out.pop("birth_year", None), out.pop("birth_month", None)
    if by and bm and 1 <= bm <= 12:
        from .answers import age_from_ym
        out["age"], out["birth_ym"] = age_from_ym(by, bm), f"{by:04d}-{bm:02d}"
    unknown = [f for f in out.pop("unknown_fields") if f in FIELDS]
    wants = out.pop("wants_result")
    facts = out.pop("facts")
    updates = {k: v for k, v in out.items() if v is not None}
    return {"updates": updates, "unknown_fields": unknown, "wants_result": wants, "facts": facts}


# ---------- (2) 범주형/수동 조건 판정 ----------

class Judgment(BaseModel):
    key: str = Field(description="입력으로 받은 조건 key 그대로")
    verdict: Literal["PASS", "FAIL", "CHECK_REQUIRED"]
    reason: str = Field(description="판정 이유. 사용자에게 보여줄 한 두 문장, 해요체")


class Judgments(BaseModel):
    items: list[Judgment]


JUDGE_SYSTEM = """너는 정부 혜택 자격 조건 판정자야. 범주형 조건만 판정해 (숫자 비교는 이미 다른 시스템이 했어).
각 조건의 rule을 사용자 프로필·사용자 발화와 비교해 PASS / FAIL / CHECK_REQUIRED 중 하나로 판정해.
- 근거가 분명할 때만 PASS 또는 FAIL. 정보가 부족하거나 예외 가능성이 있으면 CHECK_REQUIRED.
- 판정할 수 없는 조건(예: 금융소득종합과세 이력)은 사용자가 직접 말하지 않았다면 CHECK_REQUIRED.
- reason은 '입력하신 정보로는 ~해서 충족해요/충족하지 않아요/확인이 필요해요' 식의 해요체 한두 문장.
- 가능성만 말하지 말고 어떤 사실 때문에 그렇게 판정했는지 밝혀."""


def judge(conditions: list[dict], profile: dict, facts: list[str], user_messages: list[str]) -> dict:
    """{key: {verdict, reason}} — LLM 미사용 시 빈 dict (엔진이 규칙 판정)."""
    if not USE_LLM or not conditions:
        return {}
    user = (f"사용자 프로필: {json.dumps(profile, ensure_ascii=False)}\n"
            f"추가 사실: {json.dumps(facts, ensure_ascii=False)}\n"
            f"사용자 발화: {json.dumps(user_messages[-12:], ensure_ascii=False)}\n"
            f"판정할 조건: {json.dumps(conditions, ensure_ascii=False)}")
    try:
        parsed = gemini.generate(JUDGE_SYSTEM, [user], Judgments, temperature=0, timeout_s=15)
    except Exception as e:  # noqa: BLE001
        log.warning("LLM judge failed, using rule-based categorical checks: %s", e)
        return {}
    valid = {c["key"] for c in conditions}
    return {j.key: {"verdict": j.verdict, "reason": j.reason} for j in parsed.items if j.key in valid}


# ---------- (3) 결과 안내: Python 판정 결과를 쉬운 말로 설명 ----------

EXPLAIN_SYSTEM = """너는 정부 혜택 자격 판정 결과를 사용자에게 쉽게 설명하는 안내자야.
판정은 이미 끝났고, 너는 설명만 해.
절대 규칙:
- 입력으로 받은 판정(신청 가능 / 확인 필요 / 받기 어려워요)을 절대 바꾸거나 뒤집지 마.
- 입력에 없는 금액·기준·기간·혜택을 지어내지 마.
- '받을 수 있을 것 같아요' 같은 가능성 표현 대신, 어떤 조건 때문에 그런 결과인지 말해.
형식:
- 해요체, 4~6문장, 목록 기호 없이 자연스러운 문단 하나.
- 가장 먼저 해볼 일 하나를 마지막 문장에서 제안해 (예: 확인 필요 조건 확인, 대안 혜택 보기, 신청하러 가기)."""


def explain(evals: list[dict], profile: dict) -> str | None:
    """판정 결과 요약 설명. LLM 미사용·실패 시 None (화면은 고정 문장만 표시)."""
    if not USE_LLM:
        return None
    brief = []
    for e in evals:
        brief.append({
            "혜택": e["name"], "판정": e["overall_text"], "종합": e["overall_reason"],
            "막힌 조건": [f"{r['no']}번 {r['label']}: {r['reason']}" for r in e["results"] if r["verdict"] == "FAIL"],
            "확인 필요 조건": [f"{r['no']}번 {r['label']}" for r in e["results"] if r["verdict"] == "CHECK_REQUIRED"],
            "대안": [a.get("name") or a["text"] for a in e["alternatives"]],
        })
    user = (f"사용자 정보: {json.dumps(profile, ensure_ascii=False)}\n"
            f"판정 결과: {json.dumps(brief, ensure_ascii=False)}")
    try:
        return gemini.generate(EXPLAIN_SYSTEM, [user], temperature=0.4, timeout_s=10) or None
    except Exception as e:  # noqa: BLE001
        log.warning("LLM explain failed: %s", e)
        return None


# ---------- (4) SNS 스크린샷 검증 ----------

class Claim(BaseModel):
    topic: Literal["지원내용", "대상·자격", "신청기간", "신청방법", "기타"]
    post_says: str = Field(description="게시글이 주장하는 내용 (짧게)")
    official_says: Optional[str] = Field(None, description="공식 공고 데이터의 해당 내용. 없으면 null")
    status: Literal["MATCH", "MISMATCH", "NOT_IN_OFFICIAL", "UNCLEAR"]
    note: str = Field(description="사용자에게 보여줄 한 문장 설명, 해요체")


class PostCheck(BaseModel):
    is_policy_post: bool = Field(description="정부·지자체 지원사업에 관한 게시글이면 true")
    policy_name: Optional[str] = Field(None, description="게시글에 적힌 정책명")
    agency: Optional[str] = Field(None, description="게시글에 적힌 기관")
    matched_benefit_id: Optional[str] = Field(None, description="공식 데이터 목록 중 같은 정책의 id. 확실하지 않으면 null")
    match_reason: str = Field(description="그 정책으로 판단한(또는 못 찾은) 이유 한 문장")
    claims: list[Claim]
    freshness: Literal["CURRENT", "OUTDATED", "UNKNOWN"]
    freshness_note: str
    summary: str = Field(description="검증 결과 요약 1~2문장, 해요체")


VERIFY_SYSTEM = """너는 SNS에서 퍼지는 정부 지원사업 게시글을 공식 공고 데이터와 대조하는 검증 담당자야.
1. 이미지에서 정책명, 기관, 지원내용, 대상·자격, 신청기간, 신청방법을 읽어.
2. 아래 '공식 데이터 목록'에서 같은 정책을 찾아 matched_benefit_id에 id를 넣어. 이름이 비슷해도 다른 정책일 수 있으니 확실할 때만 넣고, 아니면 null.
3. 게시글의 주장마다 공식 데이터와 비교해 MATCH / MISMATCH / NOT_IN_OFFICIAL / UNCLEAR 로 표시해.
4. 신청기간이 오늘 날짜 기준으로 지났거나 공식 데이터와 다른 회차면 freshness=OUTDATED.
주의:
- 게시글을 '가짜', '사기'라고 단정하지 마. '공식 공고와 다른 내용이 있어요'처럼 사실만 말해.
- 공식 데이터에 없는 내용을 지어내지 마. 모르면 UNCLEAR.
- 지원사업 게시글이 아니면 is_policy_post=false, claims는 빈 배열."""


def verify_post(image_b64: str, media_type: str, catalog: list[dict], today: str) -> dict:
    """스크린샷 → 정책 추출 + 공식 데이터 대조. LLM 모드에서만 동작."""
    if not USE_LLM:
        raise RuntimeError("이미지 분석은 AI 모드(API 키 설정)에서만 동작해요.")
    prompt = (f"오늘 날짜: {today}\n공식 데이터 목록:\n{json.dumps(catalog, ensure_ascii=False)}\n\n"
              "이 게시글을 검증해줘.")
    try:
        parsed = gemini.generate(VERIFY_SYSTEM, [gemini.image_part(base64.b64decode(image_b64), media_type), prompt],
                                 PostCheck, temperature=0, timeout_s=20, model=gemini.VISION_MODEL)
    except Exception as e:  # noqa: BLE001
        log.warning("LLM verify failed: %s", e)
        raise RuntimeError("지금 AI 이용자가 많아 이미지를 분석하지 못했어요. 잠시 후 다시 시도해주세요.") from e
    return parsed.model_dump()
