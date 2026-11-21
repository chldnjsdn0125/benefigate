"""팀 요구사항 반영: 동의 절차 · 공통 기본정보 Q1~Q7 · 선택지 답 · 분기 · 관심 분야 · 내 정보 수정/삭제."""
import os
from datetime import date

os.environ["BENEFIT_MODE"] = "rule"

from fastapi.testclient import TestClient  # noqa: E402
from conftest import start  # noqa: E402

from app.answers import age_from_ym, parse_answer  # noqa: E402
from app.engine import CHECK, FAIL, PASS, evaluate_all, load_benefits  # noqa: E402
from app.fields import UNKNOWN, employment_from_activities  # noqa: E402
from app.main import PRIVACY_VERSION, app  # noqa: E402

B = load_benefits()


def by_id(evals):
    return {e["id"]: e for e in evals}


def answer(c, sid, text):
    return c.post("/api/chat", json={"session_id": sid, "message": text}).json()


# ---------- 1. 동의 절차 ----------

def test_no_personal_questions_before_consent():
    c = TestClient(app)
    r = c.post("/api/chat", json={"message": "26살 월세 살아요"})
    assert r.status_code == 403
    st = c.get("/api/state").json()
    assert st["consent"] is None and st["questions"] == []        # 동의 전엔 질문도 안 함


def test_consent_records_time_and_policy_version_then_asks_q1():
    c = TestClient(app)
    r = c.post("/api/consent", json={"agree": True}).json()
    assert r["consent"]["version"] == PRIVACY_VERSION and r["consent"]["at"]
    assert r["questions"][0]["field"] == "age" and r["questions"][0]["input"] == "ym"


def test_decline_or_withdraw_deletes_everything():
    c = TestClient(app)
    sid = start(c)
    answer(c, sid, "2000년 3월")
    r = c.post("/api/consent", json={"session_id": sid, "agree": False}).json()
    assert r["browse_only"] is True
    assert c.post("/api/chat", json={"session_id": sid, "message": "서울"}).status_code == 403
    feed = c.post("/api/feed", json={"session_id": sid}).json()
    assert len(feed["stories"]) == len(B)                           # 둘러보기는 그대로


# ---------- 2. 공통 기본정보 Q1~Q7 (선택지 답은 AI 없이 바로) ----------

def test_basic_questions_in_order_with_choice_answers():
    c = TestClient(app)
    sid = start(c)
    order = []
    replies = {"age": "2000년 3월", "region": "서울특별시", "living_with": "혼자 거주", "housing_type": "월세",
               "monthly_income": "100~200만 원 미만", "activities": "대학생, 아르바이트", "interests": "주거 지원"}
    r = c.get(f"/api/state?session_id={sid}").json()
    while r["questions"] and r["questions"][0]["field"] in replies:
        f = r["questions"][0]["field"]
        order.append(f)
        r = answer(c, sid, replies[f])
    assert order == ["age", "region", "living_with", "housing_type", "monthly_income", "activities", "interests"]
    prof = {p["field"]: p["value"] for p in r["profile"]}
    assert prof["region"] == "서울" and prof["activities"] == "대학생, 아르바이트"
    assert prof["monthly_income"] == "100~200만 원 미만" and "2000년 3월생" in prof["age"]
    assert prof["employment_status"] == "재직"                       # 대학생+알바 → 일하는 중
    # 관심 분야(주거) 혜택이 필요로 하는 것만 추가로 묻는다
    assert r["questions"][0]["field"] in ("deposit", "monthly_rent", "is_homeless", "is_household_head", "assets",
                                          "parent_monthly_income", "parent_household_size")


def test_parse_answer_formats():
    today = date(2026, 11, 21)
    assert parse_answer("2000년 3월", "age", today) == {"age": 26, "birth_ym": "2000-03"}
    assert parse_answer("2000-12", "age", today)["age"] == 25                 # 12월생은 아직 생일 전
    assert parse_answer("경기도", "region") == {"region": "경기"}
    assert parse_answer("소득 없음", "monthly_income") == {"monthly_income": 0}
    assert parse_answer("400만 원 이상", "monthly_income")["monthly_income_range"] == [400, None]
    assert parse_answer("답변 건너뛰기", "monthly_income") == {"monthly_income": UNKNOWN}
    assert parse_answer("모든 혜택 추천받기, 주거 지원", "interests") == {"interests": ["모든 혜택 추천받기"]}
    assert parse_answer("월 150 벌어요", "monthly_income") is None             # 자유 입력은 추출기로
    assert parse_answer("임신·출산·육아, 주거 지원", "interests") == {"interests": ["임신·출산·육아", "주거 지원"]}  # 이름에 '·'가 든 선택지
    assert age_from_ym(1992, 1, today) == 34


def test_activity_to_employment_status():
    assert employment_from_activities(["대학생", "아르바이트"]) == "재직"
    assert employment_from_activities(["취업준비생"]) == "구직"
    assert employment_from_activities(["대학생"]) == "학생"


# ---------- 3. 소득 구간 판정 ----------

def test_income_bracket_is_judged_on_both_ends():
    base = dict(age=26, household_size=1)
    # 1인 기준중위소득 60% = 153.8만원
    low = by_id(evaluate_all(B, {**base, "monthly_income_range": [1, 99]}))["youth_monthly_rent"]
    assert low["results"][5]["verdict"] == PASS                     # 구간 전체가 기준 이하
    high = by_id(evaluate_all(B, {**base, "monthly_income_range": [200, 299]}))["youth_monthly_rent"]
    assert high["results"][5]["verdict"] == FAIL                    # 구간 전체가 기준 초과
    mid = by_id(evaluate_all(B, {**base, "monthly_income_range": [100, 199]}))["youth_monthly_rent"]
    r = mid["results"][5]
    assert r["verdict"] == CHECK and "걸쳐" in r["reason"]           # 구간이 기준에 걸침 → 확인 필요


# ---------- 4. 내 정보 조회·수정·삭제 ----------

def test_edit_and_delete_profile():
    c = TestClient(app)
    sid = start(c)
    answer(c, sid, "2000년 3월")
    r = answer(c, sid, "부산")
    assert {p["field"]: p["value"] for p in r["profile"]}["region"] == "부산"
    q = c.post("/api/profile/ask", json={"session_id": sid, "field": "region"}).json()
    assert q["questions"][0]["field"] == "region"
    r = answer(c, sid, "서울")
    assert {p["field"]: p["value"] for p in r["profile"]}["region"] == "서울"   # 수정 → 다시 판정
    r = c.delete(f"/api/profile?session_id={sid}").json()
    assert r["profile"] == [] and r["consent"]                        # 정보만 지우고 동의는 유지
    assert r["questions"][0]["field"] == "age"
