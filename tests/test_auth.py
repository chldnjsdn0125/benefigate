"""카카오·구글 SSO 흐름 테스트 (외부 서버 호출은 fetch_user를 가짜로 바꿔서 확인)."""
import os
from urllib.parse import parse_qs, urlparse

os.environ["BENEFIT_MODE"] = "rule"

from fastapi.testclient import TestClient  # noqa: E402

from app import auth  # noqa: E402
from app.main import app  # noqa: E402


def _client():
    return TestClient(app, follow_redirects=False)


def test_login_page_and_logged_out_state(monkeypatch):
    monkeypatch.delenv("KAKAO_REST_API_KEY", raising=False)
    c = _client()
    assert "카카오 로그인" in c.get("/login").text
    me = c.get("/api/me").json()
    assert me["user"] is None and me["providers"]["kakao"] is False


def test_not_configured_provider_goes_back_with_message(monkeypatch):
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    r = _client().get("/auth/google/login")
    assert r.status_code == 303 and r.headers["location"].startswith("/login?error=not_configured")


def test_kakao_full_flow_sets_only_name_and_redirects_to_next(monkeypatch):
    monkeypatch.setenv("KAKAO_REST_API_KEY", "test-key")
    c = _client()
    r = c.get("/auth/kakao/login?next=/saved")
    url = urlparse(r.headers["location"])
    q = parse_qs(url.query)
    assert url.netloc == "kauth.kakao.com" and q["client_id"] == ["test-key"]
    assert q["redirect_uri"][0].endswith("/auth/kakao/callback") and q["scope"] == ["profile_nickname"]

    async def fake_fetch(provider, code, redirect_uri):
        assert code == "abc"
        return {"provider": "kakao", "id": "123", "name": "서연"}
    monkeypatch.setattr(auth, "fetch_user", fake_fetch)
    r = c.get(f"/auth/kakao/callback?code=abc&state={q['state'][0]}")
    assert r.status_code == 303 and r.headers["location"] == "/consent?next=%2Fsaved"   # 처음엔 동의 화면
    assert c.get("/api/me").json()["user"] == {"name": "서연", "provider": "kakao"}

    c.post("/auth/logout")
    assert c.get("/api/me").json()["user"] is None


def test_wrong_state_is_rejected(monkeypatch):
    monkeypatch.setenv("KAKAO_REST_API_KEY", "test-key")
    c = _client()
    c.get("/auth/kakao/login")
    r = c.get("/auth/kakao/callback?code=abc&state=forged")
    assert r.headers["location"] == "/login?error=state"
    assert c.get("/api/me").json()["user"] is None


def test_next_cannot_point_to_another_site(monkeypatch):
    monkeypatch.setenv("KAKAO_REST_API_KEY", "test-key")
    for bad in ["//evil.com", "https://evil.com", "/\\evil.com"]:
        assert auth._safe_next(bad) == "/"
    assert auth._safe_next("/saved") == "/saved"


def test_user_cancel_on_consent_screen(monkeypatch):
    monkeypatch.setenv("KAKAO_REST_API_KEY", "test-key")
    c = _client()
    c.get("/auth/kakao/login")
    assert c.get("/auth/kakao/callback?error=access_denied").headers["location"] == "/login?error=cancelled"
