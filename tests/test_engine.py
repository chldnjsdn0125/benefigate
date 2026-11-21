"""규칙 모드(API 키 없이) 판정 엔진 테스트: BENEFIT_MODE=rule pytest"""
import os

os.environ["BENEFIT_MODE"] = "rule"

from fastapi.testclient import TestClient  # noqa: E402
from conftest import start  # noqa: E402

from app.engine import CHECK, FAIL, MISSING, PASS, evaluate_all, load_benefits, next_questions  # noqa: E402
from app.fields import UNKNOWN  # noqa: E402
from app.main import app  # noqa: E402
from app.rule_extract import parse_money  # noqa: E402

B = load_benefits()


def by_id(evals):
    return {e["id"]: e for e in evals}


def test_parse_money():
    assert parse_money("1억 2천") == 12000
    assert parse_money("5천만원") == 5000
    assert parse_money("50만원") == 50
    assert parse_money("1,000") == 1000
    assert parse_money("3억 4500만원") == 34500


def test_missing_fields_trigger_questions():
    # 공통 기본정보(출생연월 → 지역 → 동거 → 주거 → 소득 → 활동 → 관심)를 한 번에 하나씩, 답한 건 건너뜀
    p = {"age": 27}
    evals = evaluate_all(B, p)
    assert next_questions(evals, p) == ["region"]
    p = {"age": 27, "region": "서울", "living_with": "혼자 거주", "housing_type": "월세", "monthly_income": 150,
         "activities": ["직장인"], "interests": ["주거 지원"]}
    qs = next_questions(evaluate_all(B, p), p)
    # 기본정보가 끝나면 관심 분야(주거) 혜택이 필요로 하는 것만 — 자산형성 혜택 질문은 하지 않음
    assert qs and qs[0] in ("deposit", "monthly_rent", "is_homeless", "is_household_head", "parent_monthly_income",
                            "parent_household_size", "assets")


def test_rent_benefit_full_pass():
    p = dict(age=26, housing_type="월세", living_with_parents=False, employment_status="재직",
             monthly_income=140, deposit=500, monthly_rent=40, is_homeless=True, is_household_head=True,
             household_size=1, parent_monthly_income=300, parent_household_size=3, assets=1500)
    e = by_id(evaluate_all(B, p))["youth_monthly_rent"]
    assert [r["verdict"] for r in e["results"]] == [PASS] * 8
    assert e["overall"] == PASS


def test_living_with_parents_fails_rent_and_suggests_alternative():
    e = by_id(evaluate_all(B, dict(age=25, living_with_parents=True)))["youth_monthly_rent"]
    assert e["overall"] == FAIL
    assert e["results"][1]["verdict"] == FAIL
    assert any(a["benefit_id"] == "youth_future_savings" for a in e["alternatives"])


def test_income_near_threshold_is_check_required():
    # 1인 기준중위소득 256.4만원의 60% = 153.8만원, 150만원은 경계 근처 → 확인 필요
    p = dict(monthly_income=150, household_size=1)
    e = by_id(evaluate_all(B, p))["youth_monthly_rent"]
    assert e["results"][5]["verdict"] == CHECK


def test_unknown_answer_is_check_not_fail():
    e = by_id(evaluate_all(B, dict(assets=UNKNOWN)))["youth_monthly_rent"]
    assert e["results"][7]["verdict"] == CHECK


def test_age_out_of_range_fails_everything_age_based():
    aged = {b.id for b in B.values() if any(c.field == "age" for c in b.conditions)}
    evals = evaluate_all(B, dict(age=40))
    assert all(e["overall"] == FAIL for e in evals if e["id"] in aged)
    # 만 36세: 39세까지인 혜택만 남음 (+ 나이 조건이 없는 혜택)
    alive = {e["id"] for e in evaluate_all(B, dict(age=36)) if e["overall"] != FAIL and e["id"] in aged}
    assert alive == {"seoul_youth_rent", "lh_youth_purchase_rental", "jeonse_guarantee_fee", "youth_tomorrow_savings"}


def test_manual_condition_always_check():
    e = by_id(evaluate_all(B, {}))["youth_future_savings"]
    assert e["results"][3]["verdict"] == CHECK      # '직전년도 소득' — 서비스가 대신 판단 못 함
    assert e["results"][0]["verdict"] == MISSING


def test_chat_flow_reaches_final():
    c = TestClient(app)
    r = c.post("/api/chat", json={"session_id": start(c), "message": "29살 취준생이고 부모님이랑 같이 살아요. 소득은 없어요"}).json()
    sid = r["session_id"]
    assert not r["final"] and r["questions"]
    r = c.post("/api/chat", json={"session_id": sid, "message": "", "force_result": True}).json()
    assert r["final"]
    e = by_id(r["benefits"])
    assert e["youth_monthly_rent"]["overall"] == FAIL
    assert e["national_employment_support"]["results"][1]["verdict"] == PASS


def test_ics():
    c = TestClient(app)
    r = c.get("/api/ics/youth_tomorrow_savings")
    assert r.status_code == 200 and "BEGIN:VALARM" in r.text
    assert c.get("/api/ics/beotimmok_youth").status_code == 404


def test_rule_extract_income_and_unrelated_answer():
    from app.rule_extract import extract
    u = extract("26살이고 편의점 알바로 월 140 벌어요", [])["updates"]
    assert u["monthly_income"] == 140 and u["employment_status"] == "재직"
    # 소득을 물었는데 엉뚱한 답이 오면 0으로 채우지 않는다
    assert "monthly_income" not in extract("집 없어요", ["monthly_income"])["updates"]
    assert extract("없어요", ["monthly_income"])["updates"]["monthly_income"] == 0


def test_force_result_marks_blanks_as_check_with_honest_reason():
    evals = by_id(evaluate_all(B, dict(age=24), final=True))
    r = evals["youth_tomorrow_savings"]["results"][1]
    assert r["verdict"] == CHECK and "입력하지 않아" in r["reason"]


SEOYEON = {"living_with": "혼자 거주", "activities": "직장인", "interests": "모든 혜택 추천받기",
           "living_with_parents": "혼자 살아요", "region": "서울", "deposit": "1000만원", "monthly_rent": "50만원",
           "is_homeless": "집 없어요", "is_household_head": "네, 세대주예요", "household_size": "1명",
           "parent_monthly_income": "500만원", "parent_household_size": "3명", "assets": "2000만원"}


def test_user_scenario_seoyeon():
    """기획 시나리오: 26살·월세·연봉 2,800 → 청년월세는 소득으로 탈락, 소득 기준이 다른 주거 혜택 2개 제안."""
    c = TestClient(app)
    r = c.post("/api/chat", json={"session_id": start(c), "message": "26살, 월세, 연봉 2,800만 원"}).json()
    sid = r["session_id"]
    assert r["questions"][0]["field"] == "region"  # 이미 말한 나이·주거·소득은 건너뛰고 다음 기본정보
    while r["questions"]:
        r = c.post("/api/chat", json={"session_id": sid, "message": SEOYEON[r["questions"][0]["field"]]}).json()
    e = by_id(r["benefits"])
    rent = e["youth_monthly_rent"]
    assert rent["overall"] == FAIL and "소득" in rent["overall_reason"]
    alt_ids = {a["benefit_id"] for a in rent["alternatives"]}
    assert {"seoul_youth_rent", "youth_rent_loan"} <= alt_ids
    seoul = e["seoul_youth_rent"]  # 숫자 조건은 모두 충족, '국토부 청년월세 수혜 중 아님'만 직접 확인
    assert seoul["overall"] == CHECK and not [r for r in seoul["results"] if r["verdict"] in (FAIL, MISSING)]
    assert "집주인" in e["youth_rent_loan"]["recipient"]["who"]


def test_confirm_check_condition_turns_pass():
    c = TestClient(app)
    r = c.post("/api/chat", json={"session_id": start(c), "message": "26살 서울 월세 연봉 2800, 혼자 살아요"}).json()
    sid = r["session_id"]
    r = c.post("/api/chat", json={"session_id": sid, "message": "", "force_result": True}).json()
    seoul = by_id(r["benefits"])["seoul_youth_rent"]
    checks = [x["no"] for x in seoul["results"] if x["verdict"] == CHECK]
    assert checks and seoul["overall"] == CHECK
    for no in checks:
        r = c.post("/api/confirm", json={"session_id": sid, "benefit_id": "seoul_youth_rent", "no": no}).json()
    seoul = by_id(r["benefits"])["seoul_youth_rent"]
    assert seoul["overall"] == PASS and all(x["verdict"] == PASS for x in seoul["results"])
    assert any(x["confirmed"] for x in seoul["results"])
    r = c.post("/api/confirm", json={"session_id": sid, "benefit_id": "seoul_youth_rent", "no": checks[0],
                                     "confirmed": False}).json()
    assert by_id(r["benefits"])["seoul_youth_rent"]["overall"] == CHECK


def test_debug_sessions_only_when_enabled(monkeypatch):
    c = TestClient(app)
    monkeypatch.delenv("BENEFIT_DEBUG", raising=False)
    assert c.get("/api/debug/sessions").status_code == 404
    monkeypatch.setenv("BENEFIT_DEBUG", "1")
    sid = c.post("/api/chat", json={"session_id": start(c), "message": "26살 월세 살아요"}).json()["session_id"]
    s = c.get("/api/debug/sessions").json()["sessions"][sid]
    assert s["profile"]["age"] == 26 and s["user_messages"] == ["26살 월세 살아요"]


# ---------- 혜택길잡이 AI: 스토리 피드 / SNS 검증 / 결과 안내 ----------

def test_feed_ranks_by_interest_and_excludes_failed():
    c = TestClient(app)
    r = c.post("/api/feed", json={"session_id": start(c), "profile": {"age": 26, "region": "서울", "housing_type": "월세",
                                               "employment_status": "재직", "monthly_income": 233},
                                   "interests": ["주거"]}).json()
    ids = [s["id"] for s in r["stories"]]
    assert ids and "national_employment_support" not in ids      # 재직 → 구직 조건 탈락이라 제외
    assert r["hidden_count"] >= 1
    assert "주거" in r["stories"][0]["tags"]                       # 관심 분야가 먼저
    assert r["stories"][0]["reason"]
    # 피드에서 넣은 프로필이 챗봇 세션에도 이어진다
    st = c.get("/api/state", params={"session_id": r["session_id"]}).json()
    assert any(p["field"] == "age" for p in st["profile"])


def test_verify_requires_ai_mode():
    c = TestClient(app)
    r = c.post("/api/verify", json={"image_base64": "aGVsbG8=", "media_type": "image/png"})
    assert r.status_code == 503


def test_verify_pipeline_with_mocked_llm(monkeypatch):
    import app.main as m
    monkeypatch.setattr(m.llm, "mode", lambda: "llm")
    monkeypatch.setattr(m.llm, "verify_post", lambda *a, **k: {
        "is_policy_post": True, "policy_name": "청년월세 지원", "agency": None,
        "matched_benefit_id": "youth_monthly_rent", "match_reason": "정책명이 같아요",
        "claims": [{"topic": "지원내용", "post_says": "월 30만원", "official_says": "월 최대 20만원",
                    "status": "MISMATCH", "note": "금액이 달라요"}],
        "freshness": "OUTDATED", "freshness_note": "2025년 회차예요", "summary": "다른 내용이 있어요"})
    c = TestClient(app)
    sid = c.post("/api/feed", json={"session_id": start(c), "profile": {"age": 26}}).json()["session_id"]
    r = c.post("/api/verify", json={"session_id": sid, "image_base64": "aGVsbG8=", "media_type": "image/png"}).json()
    assert r["verdict"] == "MISMATCH"                               # 다른 내용이 최신성보다 우선
    assert r["diagnosis"]["id"] == "youth_monthly_rent"
    assert r["diagnosis"]["results"][0]["verdict"] == PASS          # 개인 진단은 Python 엔진 (만 26세)


def test_verify_unknown_policy_is_not_found(monkeypatch):
    import app.main as m
    monkeypatch.setattr(m.llm, "mode", lambda: "llm")
    monkeypatch.setattr(m.llm, "verify_post", lambda *a, **k: {
        "is_policy_post": True, "policy_name": "어느 지원금", "agency": None, "matched_benefit_id": "made_up_id",
        "match_reason": "", "claims": [], "freshness": "UNKNOWN", "freshness_note": "", "summary": ""})
    r = TestClient(app).post("/api/verify", json={"image_base64": "aGVsbG8=", "media_type": "image/png"}).json()
    assert r["verdict"] == "NOT_FOUND" and r["diagnosis"] is None   # 지어낸 id는 버리고 '확인 불가'


def test_explanation_is_added_only_on_final(monkeypatch):
    import app.main as m
    monkeypatch.setattr(m.llm, "explain", lambda evals, profile: "AI 설명입니다")
    c = TestClient(app)
    r = c.post("/api/chat", json={"session_id": start(c), "message": "26살 월세"}).json()
    assert r["explanation"] is None
    r = c.post("/api/chat", json={"session_id": r["session_id"], "message": "", "force_result": True}).json()
    assert r["explanation"] == "AI 설명입니다"


def test_feed_prefers_matching_housing_type():
    _c = TestClient(app)
    r = _c.post("/api/feed", json={"session_id": start(_c), "profile": {"age": 26, "housing_type": "월세"},
                                                 "interests": ["주거"]}).json()
    assert "월세" in r["stories"][0]["tags"]


def test_feed_uses_final_verdict_after_chat_judgement():
    c = TestClient(app)
    sid = c.post("/api/chat", json={"session_id": start(c), "message": "26살 월세"}).json()["session_id"]
    chat = c.post("/api/chat", json={"session_id": sid, "message": "", "force_result": True}).json()
    feed = c.post("/api/feed", json={"session_id": sid}).json()
    want = {e["id"]: e["overall"] for e in chat["benefits"]}
    assert all(s["overall"] == want[s["id"]] for s in feed["stories"])


def test_household_head_answer_is_not_read_as_owning_a_house():
    # 무주택 질문 대기 중에 "세대주예요"라고 답해도 '예'를 '집 있음'으로 오인하면 안 된다
    from app.rule_extract import extract
    u = extract("세대주예요", ["is_homeless"])["updates"]
    assert u.get("is_household_head") is True
    assert "is_homeless" not in u
    assert extract("네 있어요", ["is_homeless"])["updates"].get("is_homeless") is False
    assert extract("없어요", ["is_homeless"])["updates"].get("is_homeless") is True
