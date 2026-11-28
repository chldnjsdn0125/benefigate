# Vercel 배포 가이드 (Vercel + Neon)

## 구조
- Vercel이 `app/main.py`의 FastAPI `app`을 자동으로 찾아 모든 요청을 처리 (별도 진입 파일·rewrites 없음)
- `static/`, `data/`는 함수에 같이 묶여 올라감 (`includeFiles`)
- 진행 중인 대화: Neon `chat_sessions` (마지막 요청 후 2시간 지나면 만료·삭제, 대화 원문은 저장 안 함)
- 로그인 사용자 데이터: Neon `user_data` (동의한 경우만, 90일)
- 두 테이블 모두 서버가 처음 뜰 때 자동 생성

## 1. 처음 한 번: 로그인·프로젝트 연결
```bash
npx vercel login                          # 브라우저로 로그인
npx vercel link --yes --project benefigate
```

## 2. 환경변수 (Vercel 대시보드 → Project → Settings → Environment Variables, 또는 CLI)
| 이름 | 값 |
|---|---|
| `GEMINI_API_KEY` | Google AI Studio 키 |
| `DATABASE_URL` | Neon 연결 주소 (**Pooled**, `-pooler` 포함) |
| `SESSION_SECRET` | `python3 -c "import secrets;print(secrets.token_urlsafe(32))"` — 로컬과 **다른 값** |
| `PUBLIC_BASE_URL` | 실제 서비스 주소 (예: `https://benefigate.b-cube.kr`) — 로그인 후 돌아올 주소가 이 값으로 만들어져요 |
| `KAKAO_REST_API_KEY` / `KAKAO_CLIENT_SECRET` | 카카오 로그인 (Client Secret은 콘솔에서 켰을 때만) |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` | 구글 로그인 |

**`BENEFIT_DEBUG`는 절대 넣지 마세요** (모든 대화 정보가 공개돼요).

## 3. 배포
```bash
npx vercel deploy --prod
```

## 4. 카카오·구글 콘솔에 배포 주소 등록
`PUBLIC_BASE_URL`과 같은 주소로 등록해야 해요 (한 글자라도 다르면 로그인 실패).
- 카카오: Redirect URI `{PUBLIC_BASE_URL}/auth/kakao/callback`, 플랫폼 Web 도메인 `{PUBLIC_BASE_URL}`,
  동의항목 **닉네임(profile_nickname)** 설정 (안 하면 KOE205 오류)
- 구글: 승인된 리디렉션 URI `{PUBLIC_BASE_URL}/auth/google/callback`
- 미리보기 배포(주소가 매번 바뀜)에서는 소셜 로그인이 안 돼요. 운영 주소에서만 확인하세요.

## 5. 제출 전 점검
1. 시크릿 창에서 운영 주소 → 스토리 → 챗봇 탭에서 동의·대화 → "지금까지 정보로 판정하기" → 상세 시트 → 내 정보 탭
2. 챗봇 상단이 "AI 모드"인지
3. 예시 SNS 캡처 검증
4. `/api/debug/sessions` 가 404인지
5. 휴대폰으로 한 번

## 알아둘 점
- Hobby(무료) 플랜은 비상업용이에요. 공모전 시연은 괜찮아요.
- 한동안 요청이 없으면 첫 요청이 몇 초 늦어요 (함수 시작 + Neon 깨어남). 그 뒤로는 빨라요.
- 함수 최대 실행 시간은 `vercel.json`의 `maxDuration`(60초). Gemini 호출은 모델별 제한 시간과 예비 모델로 그 안에 끝나요.
- 이미지 업로드는 브라우저에서 줄여서 보내요 (Vercel 요청 크기 제한 4.5MB).
- 짧은 시간에 같은 주소로 자동 요청을 많이 보내면 Vercel 방화벽이 보안 확인 화면(403, `x-vercel-mitigated: challenge`)을 띄울 수 있어요. 보통 몇 분 뒤 풀리고, 계속되면 Project → Firewall 설정을 확인하세요.
