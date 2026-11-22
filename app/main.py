"""혜택길잡이 AI API 서버.

실행: .venv/bin/uvicorn app.main:app --reload
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.middleware.sessions import SessionMiddleware

from . import answers, auth, llm, store
from .engine import FAIL, MISSING, PASS, CHECK, evaluate_all, fmt, judgeable_conditions, load_benefits, next_questions
from .fields import FIELDS, INCOME_BRACKETS, INCOME_SKIP, INTERESTS, UNKNOWN, normalize
from .engine import is_interested

ROOT = Path(__file__).resolve().parent.parent
log = logging.getLogger(__name__)
BENEFITS = load_benefits()
# 진행 중인 대화 세션: DATABASE_URL이 있으면 Neon(chat_sessions, 2시간 만료), 없으면 서버 메모리
SESSIONS = store.SESSIONS

app = FastAPI(title="혜택길잡이 AI")
# 로그인 쿠키 (카카오·구글 SSO). 서명만 되고 암호화는 아니라서 이름·고유 ID 외엔 넣지 않는다.
app.add_middleware(
    SessionMiddleware,
    secret_key=os.getenv("SESSION_SECRET") or uuid.uuid4().hex,  # 없으면 재시작할 때마다 로그아웃됨
    session_cookie="hg_session", max_age=7 * 24 * 3600, same_site="lax",
    https_only=os.getenv("PUBLIC_BASE_URL", "").startswith("https://"),
)
app.include_router(auth.router)

# 개인정보 처리방침 버전 — 내용을 바꾸면 날짜를 올리고, 동의 기록에 이 버전이 남는다
PRIVACY_VERSION = store.PRIVACY_VERSION
CONSENT_REQUIRED = "개인정보 수집·이용에 동의해야 맞춤 진단을 할 수 있어요. 동의하지 않아도 혜택 둘러보기는 할 수 있어요."

# 요청당 AI 대기 시간 예산 (Vercel 함수 제한 60초 안). 넘으면 규칙 판정으로 폴백
REQUEST_BUDGET_S = float(os.getenv("REQUEST_BUDGET_S", "45"))


@app.middleware("http")
async def _ai_time_budget(request, call_next):
    from . import gemini

    gemini.set_deadline(REQUEST_BUDGET_S)
    return await call_next(request)


class ConsentMainIn(BaseModel):
    session_id: str | None = None
    agree: bool
    from_login: bool = False  # 로그인 화면에서 이미 동의함 → 그 동의 기록을 이 대화에 적용


class AskIn(BaseModel):
    session_id: str
    field: str


class ChatIn(BaseModel):
    session_id: str | None = None
    message: str
    force_result: bool = False


class FeedIn(BaseModel):
    session_id: str | None = None
    profile: dict = {}
    interests: list[str] = []


class VerifyIn(BaseModel):
    session_id: str | None = None
    image_base64: str
    media_type: str = "image/png"


class ConfirmIn(BaseModel):
    session_id: str
    benefit_id: str
    no: int
    confirmed: bool = True


def new_session() -> dict:
    return {"profile": {}, "pending": [], "facts": [], "user_messages": [], "judge_cache": {},
            "confirmed": set(), "final": False, "interests": [], "explanation": None,
            "consent": None}  # {"at": 동의 일시, "version": 처리방침 버전}


def get_session(sid: str | None) -> tuple[str, dict]:
    s = SESSIONS.get(sid) if sid else None
    if s is None:  # 처음이거나 만료된 대화 → 새로 시작
        sid, s = str(uuid.uuid4()), new_session()
    return sid, s


def _judgments(s: dict, evals: list[dict]) -> dict:
    conds = judgeable_conditions(BENEFITS, evals)
    key = hashlib.sha1(json.dumps([s["profile"], s["facts"], conds], ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    if key not in s["judge_cache"]:
        s["judge_cache"] = {key: llm.judge(conds, normalize(s["profile"]), s["facts"], s["user_messages"])}
    return s["judge_cache"][key]


def compose_reply(updates: dict, questions: list[str], evals: list[dict], final: bool) -> str:
    """챗봇 답변 — 묶음마다 빈 줄로 나누고, 항목은 한 줄에 하나씩."""
    blocks = []
    if updates:
        got = [f"• {d['label']}: {d['value']}" for d in profile_display(updates)]
        if got:
            blocks.append("확인했어요\n" + "\n".join(got))
    if final:
        groups = [(PASS, "✅ 신청 조건 충족"), (CHECK, "🟡 추가 자격 확인 필요"), (FAIL, "❌ 신청 조건 불충족")]
        blocks.append("공고문 조건을 하나씩 비교해 봤어요.")
        for code, title in groups:
            names = [e["name"] for e in evals if e["overall"] == code]
            if names:
                blocks.append(title + "\n" + "\n".join(f"• {n}" for n in names))
        blocks.append("아래 카드를 누르면\n조건별 판정 이유와 신청 방법을 볼 수 있어요.")
    elif questions:
        q = questions[0]
        if not FIELDS[q].get("basic"):  # 기본정보가 끝난 뒤의 추가 질문엔 이유를 붙인다
            alive = sum(e["overall"] != FAIL for e in evals)
            blocks.append(f"지금 가능성이 있는 혜택은 {alive}개예요.\n정확히 판정하려면 몇 가지만 더 여쭤볼게요.")
        blocks.append(FIELDS[q]["question"])
    return "\n\n".join(blocks)


@app.post("/api/chat")
def chat(body: ChatIn, request: Request):
    sid, s = get_session(body.session_id)
    if not s.get("consent"):  # 동의 전에는 개인정보 질문·분석을 하지 않는다
        raise HTTPException(403, CONSENT_REQUIRED)
    msg = body.message.strip()

    ext = {"updates": {}, "unknown_fields": [], "wants_result": False, "facts": []}
    if msg:
        s["user_messages"].append(msg)
        direct = answers.parse_answer(msg, s["pending"][0]) if s["pending"] else None
        # 버튼(선택지) 답은 AI 없이 바로 반영 — 빠르고 임의 추정이 없음
        ext = {**ext, "updates": direct} if direct is not None else llm.extract(msg, s["pending"], s["profile"])
    updates = {k: v for k, v in ext["updates"].items() if k in FIELDS or k in answers.EXTRA_KEYS}
    if updates.get("monthly_income") is not None:
        s["profile"].pop("monthly_income_range", None)   # 정확한 금액을 알려주면 구간은 버림
    if updates.get("age") is not None and "birth_ym" not in updates:
        s["profile"].pop("birth_ym", None)
    s["profile"].update(updates)
    for f in ext["unknown_fields"]:
        if s["profile"].get(f) is None:
            s["profile"][f] = UNKNOWN
    s["facts"] += [f for f in ext["facts"] if f not in s["facts"]]

    evals = evaluate_all(BENEFITS, s["profile"], confirmed=s["confirmed"])
    questions = next_questions(evals, s["profile"])
    final = not questions or body.force_result or ext["wants_result"]
    if final:  # 남은 빈칸은 엔진이 '확인 필요'로 판정 (final=True)
        questions = []
        evals = evaluate_all(BENEFITS, s["profile"], _judgments(s, evals), final=True, confirmed=s["confirmed"])
        # 결과 안내: 판정은 위에서 Python이 끝냈고, LLM은 그 결과를 쉬운 말로 설명만 한다
        # 설명은 덤 — 시간이 넉넉할 때만 (판정 결과는 이미 나왔으므로)
        rem = llm.gemini.remaining()
        s["explanation"] = llm.explain(evals, normalize(s["profile"])) if rem is None or rem > 12 else None
    s["pending"], s["final"] = questions, final
    resp = build_response(sid, s, evals, questions, compose_reply(updates, questions, evals, final))
    resp["explanation"] = s["explanation"] if final else None
    SESSIONS.put(sid, s)
    _persist(request, s)
    resp["ask_consent"] = _should_ask_consent(request, s)
    return resp


@app.get("/api/state")
def state(session_id: str | None = None):
    """다른 화면(피드·SNS 검증)에서 챗봇으로 넘어올 때 현재 판정 상태와 다음 질문을 가져온다."""
    sid, s = get_session(session_id)
    evals = evaluate_all(BENEFITS, s["profile"], confirmed=s["confirmed"])
    questions = [] if s["final"] or not s.get("consent") else next_questions(evals, s["profile"])
    if s["final"]:
        evals = evaluate_all(BENEFITS, s["profile"], _judgments(s, evals), final=True, confirmed=s["confirmed"])
    s["pending"] = questions
    SESSIONS.put(sid, s)
    return build_response(sid, s, evals, questions, None)


# ---------- 스토리 피드 ----------

# 내 정보가 없을 때 피드 순서 (청년들이 많이 찾는 혜택 먼저)
POPULAR = ["youth_future_savings", "k_pass", "youth_monthly_rent", "national_employment_support", "beotimmok_youth",
           "youth_dream_account", "national_scholarship", "tech_exam_fee_support", "youth_rent_loan", "seoul_youth_allowance",
           "seoul_youth_rent", "tomorrow_learning_card", "lh_youth_purchase_rental", "jeonse_guarantee_fee",
           "youth_tomorrow_savings", "seoul_hope_double_account", "gyeonggi_youth_basic_income", "youth_culture_pass",
           "pre_startup_package", "mind_investment_voucher"]

def _recommend_reason(e: dict, interests: list[str], has_profile: bool = True) -> str:
    """추천 이유 — 짧은 줄 2개 이내. 조건 목록은 바로 아래 '공고문 주요 조건'에 나오니 개수만 말한다."""
    if not has_profile:
        return "만 19~34세 청년이 많이 찾는 혜택이에요.\n내 상황을 알려주면 맞춤으로 골라드려요."
    judged = [r for r in e["results"] if r["kind"] != "manual"]
    passed = sum(r["verdict"] == "PASS" for r in judged)
    lines = []
    if hit := [t for t in e["tags"] if t in interests]:
        lines.append(f"관심 분야 '{hit[0]}' 관련 혜택이에요.")
    if passed:
        lines.append(f"공고 조건 {len(judged)}개 중 {passed}개가 이미 맞아요.")
    return "\n".join(lines) or "입력하신 정보로는\n아직 막히는 조건이 없어요."


@app.post("/api/feed")
def feed(body: FeedIn):
    """개인 맞춤 스토리 피드. 프로필로 판정해 탈락한 정책은 빼고, 관련도 순으로 카드를 만든다."""
    sid, s = get_session(body.session_id)
    if s.get("consent"):  # 동의 전에는 개인정보를 받지 않고 일반 피드만
        s["profile"].update({k: v for k, v in body.profile.items() if k in FIELDS and v not in (None, "")})
    # 관심 혜택: 챗봇 Q7 답 → 혜택 태그 (없으면 화면에서 보낸 값)
    sel = normalize(s["profile"]).get("interests")
    if isinstance(sel, list) and sel:
        s["interests"] = sorted({t for i in sel for t in INTERESTS.get(i, [])})
    elif body.interests:
        s["interests"] = body.interests
    evals = evaluate_all(BENEFITS, s["profile"], confirmed=s["confirmed"])
    if s["final"]:  # 챗봇에서 이미 최종 판정했다면 피드도 같은 결과를 보여준다
        evals = evaluate_all(BENEFITS, s["profile"], _judgments(s, evals), final=True, confirmed=s["confirmed"])
    rank = {PASS: 0, CHECK: 1, MISSING: 2}
    alive = [e for e in evals if e["overall"] != FAIL]
    housing = s["profile"].get("housing_type")  # 월세 사는 사람에게 '월세' 태그 혜택을 먼저
    today = date.today().isoformat()
    closed = lambda e: e["period"]["type"] == "window" and (e["period"].get("end") or "9999") < today  # noqa: E731
    if not s["profile"]:  # 정보가 없을 땐 인지도 높은 혜택부터 (판정 순위는 의미가 없음)
        alive.sort(key=lambda e: (closed(e), POPULAR.index(e["id"]) if e["id"] in POPULAR else len(POPULAR)))
    else:
        alive.sort(key=lambda e: (closed(e), -len(set(e["tags"]) & set(s["interests"])), -(housing in e["tags"]),
                                  rank[e["overall"]], -int(e["score"].split("/")[0])))
    stories = []
    for e in alive:
        stories.append({
            "id": e["id"], "name": e["name"], "agency": e["agency"], "summary": e["summary"], "tags": e["tags"],
            "amount": e["recipient"]["amount"], "who": e["recipient"]["who"], "period": e["period"],
            "key_conditions": [r["label"] for r in e["results"][:3]],
            "key_checks": [{"label": r["label"], "verdict": r["verdict"], "verdict_text": r["verdict_text"]}
                           for r in e["results"][:4]],
            "overall_reason": e["overall_reason"],
            "reason": _recommend_reason(e, s["interests"], bool(s["profile"])),
            "apply_url": e["apply_url"],
            "overall": e["overall"], "overall_text": e["overall_text"], "score": e["score"],
            "counts": {v: sum(1 for r in e["results"] if r["verdict"] == v) for v in (CHECK, MISSING, FAIL)},
            "data_status": e["data_status"],
        })
    SESSIONS.put(sid, s)
    return {"session_id": sid, "mode": llm.mode(), "stories": stories, "hidden_count": len(evals) - len(alive),
            "profile": build_response(sid, s, evals, [], None)["profile"]}


# ---------- SNS 스크린샷 검증 ----------

MAX_IMAGE_BYTES = 3 * 1024 * 1024  # Vercel 요청 크기 제한(4.5MB) 안 — base64는 1.33배 커짐
VERDICT_POST = {"MATCH": "공식 공고와 일치해요", "MISMATCH": "공식 공고와 다른 내용이 있어요",
                "OUTDATED": "지난 정보일 수 있어요", "NOT_FOUND": "공식 공고를 찾지 못했어요 (확인 불가)",
                "NOT_POLICY": "지원사업 게시글이 아니에요"}


@app.post("/api/verify")
def verify(body: VerifyIn):
    """스크린샷 → (LLM) 정책 추출·공식 데이터 대조 → (Python) 개인별 자격 판정."""
    if body.media_type not in ("image/png", "image/jpeg", "image/webp", "image/gif"):
        raise HTTPException(400, "PNG, JPG, WEBP 이미지만 올릴 수 있어요.")
    if len(body.image_base64) * 3 / 4 > MAX_IMAGE_BYTES:
        raise HTTPException(413, "이미지가 너무 커요. 화면 일부만 캡처해서 다시 올려주세요.")
    if llm.mode() != "llm":
        raise HTTPException(503, "이미지 분석은 AI 모드에서만 동작해요. GEMINI_API_KEY 환경변수를 넣고 서버를 다시 켜주세요.")
    sid, s = get_session(body.session_id)
    catalog = [{"id": b.id, "name": b.name, "agency": b.agency, "summary": b.summary,
                "amount": b.recipient.amount, "period": b.period.model_dump(),
                "conditions": [f"{c.no}. {c.label} — 원문: {c.source_text}" for c in b.conditions],
                "apply_site": b.apply_site} for b in BENEFITS.values()]
    try:
        check = llm.verify_post(body.image_base64, body.media_type, catalog, date.today().isoformat())
    except RuntimeError as e:
        raise HTTPException(422, str(e))
    if check.get("matched_benefit_id") not in BENEFITS:
        check["matched_benefit_id"] = None

    if not check["is_policy_post"]:
        verdict = "NOT_POLICY"
    elif not check["matched_benefit_id"]:
        verdict = "NOT_FOUND"
    elif any(c["status"] == "MISMATCH" for c in check["claims"]):
        verdict = "MISMATCH"
    elif check["freshness"] == "OUTDATED":
        verdict = "OUTDATED"
    else:
        verdict = "MATCH"

    diagnosis = None
    if check["matched_benefit_id"] and s.get("consent"):  # 개인별 자격 진단은 동의한 경우에만 (Python 엔진)
        evals = evaluate_all(BENEFITS, s["profile"], confirmed=s["confirmed"])
        diagnosis = next(e for e in evals if e["id"] == check["matched_benefit_id"])
    SESSIONS.put(sid, s)
    return {"session_id": sid, "verdict": verdict, "verdict_text": VERDICT_POST[verdict], "check": check,
            "diagnosis": diagnosis}


@app.post("/api/confirm")
def confirm(body: ConfirmIn, request: Request):
    """'확인 필요' 조건을 사용자가 직접 확인했다고 표시 (또는 취소)."""
    s = SESSIONS.get(body.session_id)
    if s is None:
        raise HTTPException(404, "대화가 만료됐어요. 처음부터 다시 시작해주세요.")
    if not s.get("consent"):
        raise HTTPException(403, CONSENT_REQUIRED)
    key = f"{body.benefit_id}:{body.no}"
    (s["confirmed"].add if body.confirmed else s["confirmed"].discard)(key)
    SESSIONS.put(body.session_id, s)
    _persist(request, s)
    evals = evaluate_all(BENEFITS, s["profile"], confirmed=s["confirmed"])
    if s["final"]:
        evals = evaluate_all(BENEFITS, s["profile"], _judgments(s, evals), final=True, confirmed=s["confirmed"])
    return build_response(body.session_id, s, evals, s["pending"], None)


def question_payload(f: str) -> dict:
    """화면에 그릴 질문: 입력 방식(input)과 선택지. 선택지를 누르면 그 글자가 채팅 메시지로 들어간다."""
    spec = FIELDS[f]
    kind = spec.get("input") or ("multi" if spec["type"] == "multi" else "chips")
    choices = spec.get("chips") or spec.get("options") or []
    if f == "monthly_income":
        choices = [*INCOME_BRACKETS, "직접 입력", *INCOME_SKIP]
    elif spec.get("skip"):
        choices = [*choices, "답변 건너뛰기"]
    return {"field": f, "question": spec["question"], "input": kind, "chips": choices, "skip": bool(spec.get("skip")),
            "basic": bool(spec.get("basic")), "label": spec["label"]}


def profile_display(p: dict) -> list[dict]:
    """내 정보 표시용 [{field, label, value}]. 출생연월·소득 구간 같은 보조 값도 사람이 읽기 좋게."""
    out = []
    for k, v in p.items():
        if k == "monthly_income_range" and p.get("monthly_income") is None and v:
            label = next((name for name, b in INCOME_BRACKETS.items() if list(b) == list(v)), f"{v[0]}~{v[1]}만원")
            out.append({"field": "monthly_income", "label": FIELDS["monthly_income"]["label"], "value": label})
        elif k in FIELDS and v is not None:
            value = fmt(k, v)
            if k == "age" and (ym := p.get("birth_ym")):
                value += f" ({ym[:4]}년 {int(ym[5:])}월생)"
            out.append({"field": k, "label": FIELDS[k]["label"], "value": value})
    return out


def build_response(sid: str, s: dict, evals: list[dict], questions: list[str], reply: str | None) -> dict:
    p = normalize(s["profile"])
    for e in evals:  # 관심 분야 혜택인지 (결과 목록에서 관심 분야를 먼저 보여줌)
        e["interested"] = is_interested(e, p)
    return {
        "session_id": sid, "mode": llm.mode(), "final": s["final"],
        "consent": s.get("consent"), "privacy_version": PRIVACY_VERSION,
        "reply": reply,
        "questions": [question_payload(q) for q in questions],
        "profile": profile_display(p),
        "benefits": evals,
    }


# ---------- 개인정보 수집·이용 동의 (필수) · 내 정보 조회·수정·삭제 ----------

@app.post("/api/consent")
def consent(body: ConsentMainIn, request: Request):
    """동의하면 동의 일시·처리방침 버전을 남기고 첫 질문(Q1)을 돌려준다.
    from_login이면 로그인 화면에서 받은 동의 기록(일시·버전)을 그대로 쓴다.
    거부(또는 철회)하면 지금까지 모은 정보를 지우고 둘러보기 모드로."""
    sid, s = get_session(body.session_id)
    if body.agree:
        if body.from_login:
            agreed = auth.login_consent(request)
            if not agreed:
                raise HTTPException(403, CONSENT_REQUIRED)
            s["consent"] = dict(agreed)
        else:
            s["consent"] = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "version": PRIVACY_VERSION}
        SESSIONS.put(sid, s)
        return state(sid)
    request.session.pop("agreed", None)  # 철회하면 로그인 때 한 동의도 더는 자동 적용하지 않음
    SESSIONS.delete(sid)
    return {"session_id": None, "consent": None, "browse_only": True}


@app.post("/api/profile/ask")
def profile_ask(body: AskIn):
    """내 정보 수정: 그 항목 질문을 다시 띄운다 (답하면 새 값으로 바뀌고 혜택을 다시 판정)."""
    s = SESSIONS.get(body.session_id)
    if s is None or not s.get("consent"):
        raise HTTPException(403, CONSENT_REQUIRED)
    if body.field not in FIELDS:
        raise HTTPException(400, "수정할 수 없는 항목이에요.")
    s["pending"], s["final"] = [body.field], False
    SESSIONS.put(body.session_id, s)
    return {"session_id": body.session_id, "questions": [question_payload(body.field)]}


@app.delete("/api/profile")
def profile_delete(session_id: str):
    """내 정보 모두 지우기 (동의는 유지 — 처음 질문부터 다시)."""
    s = SESSIONS.get(session_id)
    if s is None:
        raise HTTPException(404, "대화가 만료됐어요.")
    keep = s.get("consent")
    s.clear()
    s.update(new_session(), consent=keep)
    SESSIONS.put(session_id, s)
    return state(session_id)


# ---------- 로그인 사용자 데이터 (동의한 경우만 Neon에 저장) ----------

class ConsentIn(BaseModel):
    session_id: str | None = None
    agree: bool


class SavedIn(BaseModel):
    ids: list[str]


def _account_key(request: Request) -> str | None:
    user = request.session.get("user")
    return store.user_key(user) if user and store.available() else None


def _persist(request: Request, s: dict) -> None:
    """로그인 + 저장 동의한 사용자면 내 정보 칸과 '확인했어요' 목록을 저장 (대화 원문은 저장 안 함)."""
    key = _account_key(request)
    if not key or not request.session.get("consent"):
        return
    try:
        store.STORE.update(key, profile=s["profile"], confirmed=sorted(s["confirmed"]))
    except Exception as e:  # noqa: BLE001 — 저장 실패해도 대화는 계속
        log.warning("user_data 저장 실패: %s", e)


def _should_ask_consent(request: Request, s: dict) -> bool:
    """선택 동의(계정에 저장)는 필수 동의를 한 로그인 사용자에게만 따로 묻는다."""
    return (bool(_account_key(request)) and bool(s.get("consent")) and bool(s["profile"])
            and not request.session.get("consent") and not request.session.get("consent_declined"))


@app.post("/api/account/consent")
def account_consent(body: ConsentIn, request: Request):
    key = _account_key(request)
    if not key:
        raise HTTPException(401, "로그인하면 내 정보를 저장할 수 있어요.")
    if not body.agree:
        request.session["consent_declined"] = True
        return {"ok": True, "consent": "no"}
    s = (SESSIONS.get(body.session_id) if body.session_id else None) or new_session()
    if not s.get("consent"):
        raise HTTPException(403, CONSENT_REQUIRED)
    store.STORE.update(key, consent=True, policy_version=PRIVACY_VERSION,
                       profile=s["profile"], confirmed=sorted(s["confirmed"]))
    request.session["consent"] = True
    request.session.pop("consent_declined", None)
    return {"ok": True, "consent": "yes"}


class ResumeIn(BaseModel):
    session_id: str | None = None


@app.post("/api/account/resume")
def account_resume(request: Request, body: ResumeIn | None = None):
    """저장된 내 정보로 이어서 진단 (이번 대화에서 필수 동의를 한 뒤에만)."""
    key = _account_key(request)
    row = store.STORE.get(key) if key else None
    if not row or not row.get("consented_at") or not row["profile"]:
        raise HTTPException(404, "저장된 내 정보가 없어요.")
    sid, s = get_session(body.session_id if body else None)
    if not s.get("consent"):
        raise HTTPException(403, CONSENT_REQUIRED)
    s["profile"] = {k: v for k, v in row["profile"].items() if k in FIELDS or k in answers.EXTRA_KEYS}
    s["confirmed"] = set(row["confirmed"])
    SESSIONS.put(sid, s)
    request.session["consent"] = True
    return state(sid)


@app.post("/api/account/saved")
def account_saved(body: SavedIn, request: Request):
    """♥ 저장한 혜택 목록 동기화 (혜택 id만 — 개인정보 아님)."""
    key = _account_key(request)
    if not key:
        raise HTTPException(401, "로그인하면 저장한 혜택을 다른 기기에서도 볼 수 있어요.")
    ids = [i for i in dict.fromkeys(body.ids) if i in BENEFITS]
    store.STORE.update(key, saved=ids)
    return {"ok": True, "saved": ids}


@app.delete("/api/account/data")
def account_delete(request: Request):
    """계정에 저장된 내 정보·확인 기록·저장 목록을 모두 삭제."""
    key = _account_key(request)
    if not key:
        raise HTTPException(401, "로그인이 필요해요.")
    store.STORE.delete(key)
    request.session.pop("consent", None)
    request.session["consent_declined"] = True  # 삭제 직후 다시 묻지 않음
    return {"ok": True}


@app.get("/api/debug/sessions")
def debug_sessions():
    """개발용: 서버 메모리(SESSIONS)에 저장된 대화 상태를 그대로 보여준다.
    개인정보가 노출되므로 .env 에 BENEFIT_DEBUG=1 일 때만 열린다. 배포 환경에서는 켜지 말 것."""
    if os.environ.get("BENEFIT_DEBUG") != "1":
        raise HTTPException(404)
    out = {}
    for sid, s in SESSIONS.items():
        out[sid] = {
            "profile": s["profile"],
            "user_messages": s["user_messages"],
            "facts": s["facts"],
            "pending": s["pending"],
            "confirmed": sorted(s["confirmed"]),
            "final": s["final"],
            "judge_cache": list(s["judge_cache"].values()),
        }
    return {"count": len(out), "sessions": out}


@app.post("/api/reset")
def reset(body: dict):
    if body.get("session_id"):
        SESSIONS.delete(body["session_id"])
    return {"ok": True}


@app.get("/api/ics/{benefit_id}")
def ics(benefit_id: str):
    """마감 알림: 마감 3일 전 알람이 들어간 캘린더 파일."""
    b = BENEFITS.get(benefit_id)
    if not b or not b.period.end:
        raise HTTPException(404, "마감일이 정해진 혜택이 아니에요")
    end = date.fromisoformat(b.period.end)
    stamp = date.today().strftime("%Y%m%dT000000Z")
    body = "\r\n".join([
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//benefit-helper//KO", "BEGIN:VEVENT",
        f"UID:{benefit_id}-{b.period.end}@benefit-helper", f"DTSTAMP:{stamp}",
        f"DTSTART;VALUE=DATE:{end.strftime('%Y%m%d')}",
        f"DTEND;VALUE=DATE:{(end + timedelta(days=1)).strftime('%Y%m%d')}",
        f"SUMMARY:[신청 마감] {b.name}", f"DESCRIPTION:{b.apply_site}에서 신청: {b.apply_url}",
        "BEGIN:VALARM", "TRIGGER:-P3D", "ACTION:DISPLAY", f"DESCRIPTION:{b.name} 신청 마감 3일 전", "END:VALARM",
        "END:VEVENT", "END:VCALENDAR", ""])
    return Response(body, media_type="text/calendar",
                    headers={"Content-Disposition": f'attachment; filename="{benefit_id}.ics"'})


@app.get("/")
def index():
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/privacy")
def privacy_page():
    return FileResponse(ROOT / "static" / "privacy.html")


@app.get("/login")
def login_page():
    return FileResponse(ROOT / "static" / "login.html")


app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
