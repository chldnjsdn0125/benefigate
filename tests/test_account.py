"""로그인 사용자 데이터 저장 흐름 (DB 대신 MemoryStore로 확인)."""
import os

os.environ["BENEFIT_MODE"] = "rule"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from conftest import start  # noqa: E402

from app import auth, store  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture
def mem(monkeypatch):
    m = store.MemoryStore()
    monkeypatch.setattr(store, "STORE", m)
    return m


def login(monkeypatch, c, uid="123", name="서연"):
    monkeypatch.setenv("KAKAO_REST_API_KEY", "test-key")
    loc = c.get("/auth/kakao/login").headers["location"]
    state = loc.split("state=")[1].split("&")[0]

    async def fake(provider, code, redirect_uri):
        return {"provider": "kakao", "id": uid, "name": name}
    monkeypatch.setattr(auth, "fetch_user", fake)
    c.get(f"/auth/kakao/callback?code=x&state={state}")


def test_nothing_saved_without_login_or_consent(mem, monkeypatch):
    c = TestClient(app, follow_redirects=False)
    r = c.post("/api/chat", json={"session_id": start(c), "message": "26살 월세 살아요"}).json()
    assert r["ask_consent"] is False and mem.rows == {}

    login(monkeypatch, c)
    r = c.post("/api/chat", json={"session_id": r["session_id"], "message": "서울 살아요"}).json()
    assert r["ask_consent"] is True      # 로그인했고 정보가 생겼으니 동의를 물어봄
    assert mem.rows == {}                # 동의 전에는 저장 안 함


def test_consent_saves_profile_and_resume_restores_it(mem, monkeypatch):
    c = TestClient(app, follow_redirects=False)
    login(monkeypatch, c)
    sid = c.post("/api/chat", json={"session_id": start(c), "message": "26살 월세 살아요"}).json()["session_id"]
    assert c.post("/api/account/consent", json={"session_id": sid, "agree": True}).json()["consent"] == "yes"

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
    login(monkeypatch, c)
    sid = c.post("/api/chat", json={"session_id": start(c), "message": "26살이에요"}).json()["session_id"]
    c.post("/api/account/consent", json={"session_id": sid, "agree": False})
    assert c.post("/api/chat", json={"session_id": sid, "message": "월세 살아요"}).json()["ask_consent"] is False
    assert mem.rows == {}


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
