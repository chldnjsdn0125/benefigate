"""선택지(버튼)·정해진 형식의 답을 AI 없이 바로 프로필 값으로 바꾼다.

버튼을 누르면 그 글자가 사용자 메시지로 들어오므로, 직전 질문(pending)의 선택지와 정확히 맞으면
LLM을 부르지 않고 즉시 처리한다 (빠르고, AI가 임의로 추정할 여지가 없음).
"""
from __future__ import annotations

import re
from datetime import date

from .fields import ALL_INTERESTS, FIELDS, INCOME_BRACKETS, REGIONS, UNKNOWN

SKIP = {"답변 건너뛰기", "건너뛰기", "잘 모르겠어요", "모르겠어요", "모름", "모르겠음"}
EXTRA_KEYS = {"monthly_income_range", "birth_ym"}  # FIELDS 밖에 저장하는 보조 값

REGION_ALIASES = {
    "서울특별시": "서울", "부산광역시": "부산", "대구광역시": "대구", "인천광역시": "인천", "광주광역시": "광주",
    "대전광역시": "대전", "울산광역시": "울산", "세종특별자치시": "세종", "경기도": "경기", "강원특별자치도": "강원",
    "강원도": "강원", "충청북도": "충북", "충청남도": "충남", "전북특별자치도": "전북", "전라북도": "전북",
    "전라남도": "전남", "경상북도": "경북", "경상남도": "경남", "제주특별자치도": "제주", "제주도": "제주",
}


def region_from_text(t: str) -> str | None:
    for long, short in REGION_ALIASES.items():
        if long in t:
            return short
    for r in REGIONS:
        if re.search(rf"(?<![가-힣]){r}", t):
            return r
    return None


def age_from_ym(y: int, m: int, today: date | None = None) -> int:
    """만 나이 (출생 월까지만 알면 그 달 생일은 지난 것으로 계산)."""
    today = today or date.today()
    return today.year - y - (1 if today.month < m else 0)


def parse_ym(t: str) -> tuple[int, int] | None:
    """'2000년 3월', '2000-03', '2000.3월생' 처럼 연·월만 있는 짧은 답일 때만 (긴 문장은 AI가 처리)."""
    m = re.fullmatch(r"\s*((?:19|20)\d{2})\s*[년.\-/ ]\s*(\d{1,2})\s*월?\s*(?:생|생이에요|생입니다|이요|이에요|입니다)?\s*[.!]?\s*", t)
    if m and 1 <= int(m.group(2)) <= 12:
        return int(m.group(1)), int(m.group(2))
    return None


def _split_multi(t: str, options: list[str] | None = None) -> list[str]:
    """'A, B' 처럼 나눈다. '임신·출산·육아' 같이 이름에 '·'가 든 선택지는 통째로 먼저 맞춘다."""
    out = []
    for part in (x.strip() for x in re.split(r"[,/\n]+", t)):
        if not part:
            continue
        if options is None or part in options:
            out.append(part)
        else:
            out += [x.strip() for x in part.split("·") if x.strip()]
    return out


def parse_answer(message: str, field: str, today: date | None = None) -> dict | None:
    """직전 질문 field에 대한 정형 답이면 {키: 값}, 아니면 None (→ AI 추출로 넘김)."""
    t = message.strip()
    spec = FIELDS.get(field)
    if not t or not spec:
        return None
    if t in SKIP:
        return {field: UNKNOWN}

    if field == "age":
        if ym := parse_ym(t):
            return {"age": age_from_ym(*ym, today), "birth_ym": f"{ym[0]:04d}-{ym[1]:02d}"}
        if m := re.fullmatch(r"(?:만\s*)?(\d{2})\s*(?:살|세)?(?:이에요|예요|입니다)?\.?", t):
            return {"age": int(m.group(1))}
        return None

    if field == "monthly_income":
        if t in INCOME_BRACKETS:
            lo, hi = INCOME_BRACKETS[t]
            return {"monthly_income": 0} if hi == 0 else {"monthly_income": None, "monthly_income_range": [lo, hi]}
        return None  # 직접 입력한 금액은 규칙/AI 추출이 처리

    if field == "region":
        if len(t) > 15:  # '부산', '경기도', '서울 마포구' 같은 짧은 답만 — 긴 문장은 AI가 다른 정보까지 함께 추출
            return None
        r = region_from_text(t)
        return {"region": r} if r else None

    if spec["type"] == "enum":
        return {field: t} if t in spec["options"] else None

    if spec["type"] == "multi":
        picks = _split_multi(t, spec["options"])
        if picks and all(p in spec["options"] for p in picks):
            if field == "interests" and ALL_INTERESTS in picks:
                picks = [ALL_INTERESTS]
            return {field: list(dict.fromkeys(picks))}
        return None

    return None  # 예/아니요(bool) 답은 기존 규칙 추출기가 질문 맥락에 맞게 처리
