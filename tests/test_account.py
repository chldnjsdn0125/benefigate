"""로그인 사용자 데이터 저장 흐름 (DB 대신 MemoryStore로 확인)."""
import os

os.environ["BENEFIT_MODE"] = "rule"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from conftest import start  # noqa: E402

from app import auth, store  # noqa: E402
from app.main import PRIVACY_VERSION, app  # noqa: E402


@pytest.fixture
def mem(monkeypatch):
    m = store.MemoryStore()
    monkeypatch.setattr(store, "STORE", m)
    return m


def login(monkeypatch, c, uid="123", name="서연", save=True):
    """로그인 화면에서 [필수] 수집·이용 동의 + (save면) [선택] 계정 저장 동의 후 로그인."""
    monkeypatch.setenv("KAKAO_REST_API_KEY", "test-key")
    loc = c.get("/auth/kakao/login").headers["location"]
    state = loc.split("state=")[1].split("&")[0]

    async def fake(provider, code, redirect_uri):
        return {"provider": "kakao", "id": uid, "name": name}
    monkeypatch.setattr(auth, "fetch_user", fake)
    r = c.get(f"/auth/kakao/callback?code=x&state={state}")
    if r.headers["location"].startswith("/consent"):  # 처음이면 동의 화면
        c.post("/api/login-consent", json={"agree": True, "save": save})


def test_nothing_saved_without_login_or_save_consent(mem, monkeypatch):
    c = TestClient(app, follow_redirects=False)
    r = c.post("/api/chat", json={"session_id": start(c), "message": "26살 월세 살아요"}).json()
    assert r["ask_consent"] is False and mem.rows == {}

    login(monkeypatch, c, save=False)    # 로그인 화면에서 '계정 저장'은 체크 안 함
    r = c.post("/api/chat", json={"session_id": r["session_id"], "message": "서울 살아요"}).json()
    assert r["ask_consent"] is False     # 대화 중에 다시 묻지 않음
    (row,) = mem.rows.values()           # 동의 기록만 남고 내 정보는 저장 안 함
    assert row["profile"] == {} and row["consented_at"] is None and row["agreed_at"]


def test_consent_page_after_first_login_only(mem, monkeypatch):
    monkeypatch.setenv("KAKAO_REST_API_KEY", "test-key")

    async def fake(provider, code, redirect_uri):
        return {"provider": "kakao", "id": "9", "name": "민수"}
    monkeypatch.setattr(auth, "fetch_user", fake)

    def callback(c):
        state = c.get("/auth/kakao/login?next=/x").headers["location"].split("state=")[1].split("&")[0]
        return c.get(f"/auth/kakao/callback?code=x&state={state}").headers["location"]

    c = TestClient(app, follow_redirects=False)
    assert callback(c) == "/consent?next=%2Fx"                     # 처음 로그인 → 동의 화면
    assert c.get("/consent").status_code == 200
    assert c.get("/api/me").json()["agreed"] is None
    assert c.post("/api/login-consent", json={"agree": True, "next": "/x"}).json()["next"] == "/x"
    assert c.get("/api/me").json()["consent"] == "no"              # 저장은 선택 안 함

    c2 = TestClient(app, follow_redirects=False)
    assert callback(c2) == "/x"                                     # 다음 로그인은 바로 서비스로
    assert c2.get("/api/me").json()["agreed"]["version"] == PRIVACY_VERSION


def test_declining_on_consent_page_logs_out(mem, monkeypatch):
    c = TestClient(app, follow_redirects=False)
    assert c.get("/consent").headers["location"] == "/login"        # 로그인 안 했으면 로그인 화면으로
    monkeypatch.setenv("KAKAO_REST_API_KEY", "test-key")

    async def fake(provider, code, redirect_uri):
        return {"provider": "kakao", "id": "8", "name": "지우"}
    monkeypatch.setattr(auth, "fetch_user", fake)
    state = c.get("/auth/kakao/login").headers["location"].split("state=")[1].split("&")[0]
    c.get(f"/auth/kakao/callback?code=x&state={state}")
    assert c.post("/api/login-consent", json={"agree": False}).json()["next"] == "/"
    assert c.get("/api/me").json()["user"] is None and mem.rows == {}


def test_login_consent_applies_to_chat_without_consent_card(mem, monkeypatch):
    c = TestClient(app, follow_redirects=False)
    assert c.post("/api/consent", json={"agree": True, "from_login": True}).status_code == 403  # 로그인 동의 없이는 불가
    login(monkeypatch, c)
    me = c.get("/api/me").json()
    assert me["agreed"]["version"] == PRIVACY_VERSION and me["consent"] == "yes"
    r = c.post("/api/consent", json={"agree": True, "from_login": True}).json()
    assert r["consent"] == me["agreed"] and r["questions"][0]["field"] == "age"   # 로그인 때 동의 일시 그대로
    r = c.post("/api/chat", json={"session_id": r["session_id"], "message": "2000년 3월"}).json()
    assert r["ask_consent"] is False
    (row,) = mem.rows.values()
    assert row["profile"]["age"] and row["policy_version"] == PRIVACY_VERSION       # 저장 동의 → 바로 저장

    c.post("/api/consent", json={"session_id": r["session_id"], "agree": False})  # 철회
    assert c.get("/api/me").json()["agreed"] is None


def test_consent_saves_profile_and_resume_restores_it(mem, monkeypatch):
    c = TestClient(app, follow_redirects=False)
    login(monkeypatch, c)
    sid = c.post("/api/chat", json={"session_id": start(c), "message": "26살 월세 살아요"}).json()["session_id"]

    (key, row), = mem.rows.items()
    assert key != "123" and len(key) == 64          # 카카오 ID 원문 대신 해시
    assert row["profile"]["age"] == 26 and row["consented_at"]

    c.post("/api/chat", json={"session_id": sid, "message": "월 230 벌어요"})
    assert mem.rows[key]["profile"]["monthly_income"] == 230   # 동의 후에는 대화할 때마다 갱신
    assert "user_messages" not in mem.rows[key]               # 대화 원문은 저장 안 함

    me = c.get("/api/me").json()
    assert me["consent"] == "yes" and me["has_saved_profile"] is True

    # 새 기기/새로고침: 저장된 정보로 새 대화 시작
    c2 = TestClient(app, follow_redirects=False)
    login(monkeypatch, c2)
    r = c2.post("/api/account/resume", json={"session_id": start(c2)}).json()
    labels = {p["field"]: p["value"] for p in r["profile"]}
    assert labels["age"] == "26세" and r["session_id"] != sid


def test_decline_stops_asking(mem, monkeypatch):
    c = TestClient(app, follow_redirects=False)
    login(monkeypatch, c, save=False)
    sid = c.post("/api/chat", json={"session_id": start(c), "message": "26살이에요"}).json()["session_id"]
    c.post("/api/account/consent", json={"session_id": sid, "agree": False})
    assert c.post("/api/chat", json={"session_id": sid, "message": "월세 살아요"}).json()["ask_consent"] is False
    assert all(r["profile"] == {} for r in mem.rows.values())


def test_saved_sync_and_delete(mem, monkeypatch):
    c = TestClient(app, follow_redirects=False)
    login(monkeypatch, c)
    r = c.post("/api/account/saved", json={"ids": ["youth_monthly_rent", "없는혜택", "youth_monthly_rent"]}).json()
    assert r["saved"] == ["youth_monthly_rent"]
    assert c.get("/api/me").json()["saved"] == ["youth_monthly_rent"]

    assert c.delete("/api/account/data").json()["ok"] is True
    assert mem.rows == {} and c.get("/api/me").json()["has_saved_profile"] is False


def test_account_endpoints_need_login(mem):
    c = TestClient(app, follow_redirects=False)
    assert c.post("/api/account/saved", json={"ids": []}).status_code == 401
    assert c.delete("/api/account/data").status_code == 401
    assert c.post("/api/account/resume").status_code == 404
