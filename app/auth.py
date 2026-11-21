"""카카오 · 구글 소셜 로그인 (OAuth 2.0 authorization code 방식).

- 자체 회원가입/비밀번호는 없다.
- DB 없이, 서명된 쿠키(세션 미들웨어)에 최소 정보만 담는다: 제공자, 고유 ID, 이름.
- 대화에서 입력한 소득·주거 정보는 로그인 정보와 연결하지 않는다.

필요한 .env 값 (.env.example 참고)
  SESSION_SECRET                       쿠키 서명 키 (없으면 실행할 때마다 새로 만들어 재시작 시 로그아웃됨)
  KAKAO_REST_API_KEY, KAKAO_CLIENT_SECRET(선택)
  GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET
  PUBLIC_BASE_URL                      배포 주소 (예: https://example.com). 비우면 요청 주소를 그대로 씀
"""
from __future__ import annotations

import os
import secrets
from datetime import datetime, timezone
from urllib.parse import urlencode

import httpx2 as httpx  # 이 환경의 HTTP 클라이언트 (starlette 테스트 클라이언트도 httpx2 사용)
from fastapi import APIRouter, HTTPException, Request
from pathlib import Path

from fastapi.responses import FileResponse, RedirectResponse
from pydantic import BaseModel

from . import store

STATIC = Path(__file__).resolve().parent.parent / "static"
router = APIRouter()

PROVIDERS = {
    "kakao": {
        "authorize": "https://kauth.kakao.com/oauth/authorize",
        "token": "https://kauth.kakao.com/oauth/token",
        "userinfo": "https://kapi.kakao.com/v2/user/me",
        "id_env": "KAKAO_REST_API_KEY",
        "secret_env": "KAKAO_CLIENT_SECRET",  # 카카오 콘솔에서 Client Secret을 켰을 때만 필요
        "secret_required": False,
        "scope": "profile_nickname",          # 닉네임만 요청 (이메일·전화번호 안 받음)
    },
    "google": {
        "authorize": "https://accounts.google.com/o/oauth2/v2/auth",
        "token": "https://oauth2.googleapis.com/token",
        "userinfo": "https://openidconnect.googleapis.com/v1/userinfo",
        "id_env": "GOOGLE_CLIENT_ID",
        "secret_env": "GOOGLE_CLIENT_SECRET",
        "secret_required": True,
        "scope": "openid profile",            # 이름만 요청 (이메일 안 받음)
    },
}


def _spec(provider: str) -> dict:
    if provider not in PROVIDERS:
        raise HTTPException(404, "지원하지 않는 로그인 방식이에요.")
    return PROVIDERS[provider]


def configured(provider: str) -> bool:
    spec = PROVIDERS[provider]
    return bool(os.getenv(spec["id_env"])) and (not spec["secret_required"] or bool(os.getenv(spec["secret_env"])))


def _redirect_uri(request: Request, provider: str) -> str:
    base = os.getenv("PUBLIC_BASE_URL") or str(request.base_url).rstrip("/")
    return f"{base.rstrip('/')}/auth/{provider}/callback"


def _safe_next(path: str | None) -> str:
    """로그인 후 돌아갈 주소는 우리 사이트 안의 경로만 허용 (외부 사이트로 튕기는 공격 방지)."""
    if path and path.startswith("/") and not path.startswith("//") and "\\" not in path:
        return path
    return "/"


def login_consent(request: Request) -> dict | None:
    """로그인 직후 동의 화면에서 받은 [필수] 수집·이용 동의 기록 (지금 처리방침 버전일 때만 유효)."""
    a = request.session.get("agreed")
    return a if a and a.get("version") == store.PRIVACY_VERSION else None


@router.get("/auth/{provider}/login")
def login(provider: str, request: Request, next: str = "/"):
    spec = _spec(provider)
    if not configured(provider):
        return RedirectResponse(f"/login?error=not_configured&provider={provider}", status_code=303)
    state = secrets.token_urlsafe(24)  # CSRF 방지: 돌아왔을 때 같은 값인지 확인
    request.session["oauth"] = {"state": state, "provider": provider, "next": _safe_next(next)}
    params = {
        "client_id": os.getenv(spec["id_env"]),
        "redirect_uri": _redirect_uri(request, provider),
        "response_type": "code",
        "state": state,
        "scope": spec["scope"],
    }
    if provider == "google":
        params["prompt"] = "select_account"
    return RedirectResponse(f"{spec['authorize']}?{urlencode(params)}", status_code=302)


async def fetch_user(provider: str, code: str, redirect_uri: str) -> dict:
    """인가 코드 → 액세스 토큰 → 사용자 정보. 이름과 고유 ID만 꺼낸다."""
    spec = PROVIDERS[provider]
    data = {"grant_type": "authorization_code", "client_id": os.getenv(spec["id_env"]),
            "redirect_uri": redirect_uri, "code": code}
    if secret := os.getenv(spec["secret_env"]):
        data["client_secret"] = secret
    async with httpx.AsyncClient(timeout=10) as client:
        t = await client.post(spec["token"], data=data)
        t.raise_for_status()
        token = t.json()["access_token"]
        u = await client.get(spec["userinfo"], headers={"Authorization": f"Bearer {token}"})
        u.raise_for_status()
        info = u.json()
    if provider == "kakao":
        profile = (info.get("kakao_account") or {}).get("profile") or {}
        name = profile.get("nickname") or (info.get("properties") or {}).get("nickname")
        return {"provider": "kakao", "id": str(info["id"]), "name": name or "카카오 사용자"}
    return {"provider": "google", "id": str(info["sub"]), "name": info.get("name") or "Google 사용자"}


@router.get("/auth/{provider}/callback")
async def callback(provider: str, request: Request, code: str | None = None,
                   state: str | None = None, error: str | None = None):
    _spec(provider)
    saved = request.session.pop("oauth", None)
    if error:  # 사용자가 동의 화면에서 취소
        return RedirectResponse("/login?error=cancelled", status_code=303)
    if (not saved or saved.get("provider") != provider or not code or not state
            or not secrets.compare_digest(state, saved.get("state", ""))):
        return RedirectResponse("/login?error=state", status_code=303)
    try:
        user = await fetch_user(provider, code, _redirect_uri(request, provider))
    except (httpx.HTTPError, KeyError, ValueError):
        return RedirectResponse(f"/login?error=failed&provider={provider}", status_code=303)
    request.session["user"] = user
    nxt = saved.get("next", "/")
    # 지금 처리방침 버전에 동의한 적이 있으면 바로 서비스로, 없으면 동의 화면으로
    row = None
    if store.available():
        try:
            row = store.STORE.get(store.user_key(user))
        except Exception:  # noqa: BLE001 — DB가 잠깐 안 되면 동의 화면에서 다시 받음
            row = None
    if row and row.get("agreed_version") == store.PRIVACY_VERSION and row.get("agreed_at"):
        request.session["agreed"] = {"at": row["agreed_at"], "version": row["agreed_version"]}
        return RedirectResponse(nxt, status_code=303)
    return RedirectResponse(f"/consent?{urlencode({'next': nxt})}", status_code=303)


@router.get("/consent")
def consent_page(request: Request):
    """로그인 직후 동의 화면 (로그인 안 했으면 로그인 화면으로)."""
    if not request.session.get("user"):
        return RedirectResponse("/login", status_code=303)
    return FileResponse(STATIC / "consent.html")


class LoginConsentIn(BaseModel):
    agree: bool          # [필수] 맞춤 추천을 위한 개인정보 수집·이용
    save: bool = False   # [선택] 내 정보를 계정에 저장
    next: str = "/"


@router.post("/api/login-consent")
def login_consent_submit(body: LoginConsentIn, request: Request):
    user = request.session.get("user")
    if not user:
        raise HTTPException(401, "로그인이 필요해요.")
    if not body.agree:  # 동의하지 않으면 로그아웃 (로그인 없이 둘러보기는 가능)
        request.session.clear()
        return {"ok": True, "next": "/"}
    agreed = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "version": store.PRIVACY_VERSION}
    request.session["agreed"] = agreed
    if store.available():
        try:  # 동의 기록(일시·버전)과 저장 동의 여부를 계정에 남김 → 다음 로그인 때 다시 묻지 않음
            store.STORE.update(store.user_key(user), consent=body.save, agreed_at=agreed["at"],
                               agreed_version=agreed["version"],
                               **({"policy_version": store.PRIVACY_VERSION} if body.save else {}))
        except Exception:  # noqa: BLE001 — 기록 실패해도 이번 접속에서는 동의가 유효
            pass
    if body.save:
        request.session["consent"] = True
        request.session.pop("consent_declined", None)
    else:
        request.session.pop("consent", None)
        request.session["consent_declined"] = True  # 저장 안 함 → 대화 중에 다시 묻지 않음
    return {"ok": True, "next": _safe_next(body.next)}


@router.get("/api/me")
def me(request: Request):
    user = request.session.get("user")
    out = {"user": {"name": user["name"], "provider": user["provider"]} if user else None,
           "providers": {p: configured(p) for p in PROVIDERS},
           "storage": store.available(), "consent": None, "has_saved_profile": False, "saved": [],
           "agreed": login_consent(request) if user else None}
    if user and store.available():
        try:
            row = store.STORE.get(store.user_key(user))
        except Exception:  # noqa: BLE001 — DB가 잠깐 안 돼도 로그인 표시는 유지
            return {**out, "storage": False}
        # 이번 로그인에서 '저장 안 함'을 골랐으면 예전에 저장 동의했어도 이번엔 저장·불러오기 안 함
        consent = bool(row and row.get("consented_at")) and not request.session.get("consent_declined")
        request.session["consent"] = consent
        out.update(consent="yes" if consent else ("no" if request.session.get("consent_declined") else "ask"),
                   has_saved_profile=bool(consent and row["profile"]), saved=(row or {}).get("saved", []))
    return out


@router.post("/auth/logout")
def logout(request: Request):
    request.session.clear()
    return {"ok": True}
