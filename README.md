# 혜택길잡이 AI — 정부 혜택 자격 진단 서비스 (프로토타입)

대화로 상황을 알려주면 정부 혜택 공고문의 자격 조건과 하나씩 비교해 **충족 / 확인 필요 / 미충족**을 근거와 함께 보여주고,
신청 준비물과 단계별 신청 방법까지 안내하는 웹 서비스입니다.

- 배포: https://benefigate.b-cube.kr
- 판정은 공고문 조건을 구조화한 **규칙 엔진**이 하고, AI(Google Gemini)는 문장 이해·설명·이미지 분석에만 씁니다.
- 결과는 참고용이며 최종 수급 자격은 해당 기관의 심사로 결정됩니다.

## 실행

```bash
npm run setup                 # = python3 -m venv .venv && pip install -r requirements-dev.txt
cp .env.example .env          # GEMINI_API_KEY 등 입력 (비워두면 규칙 판정 모드로 동작)
npm run dev                   # http://localhost:8000
npm test                      # pytest
```

`.env`는 `.gitignore`로 커밋에서 제외됩니다. 키는 `.env`에만 두세요.

| 환경변수 | 용도 |
|---|---|
| `GEMINI_API_KEY` | AI 기능 (없으면 규칙 판정 모드) |
| `SESSION_SECRET` | 로그인 쿠키 서명 키 (32바이트 이상 랜덤, 개발·배포 다른 값) |
| `KAKAO_REST_API_KEY` / `KAKAO_CLIENT_SECRET` | 카카오 로그인 |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` | 구글 로그인 |
| `DATABASE_URL` | Neon Postgres (없으면 메모리 저장, 로그인 저장 기능 꺼짐) |
| `PUBLIC_BASE_URL` | 배포 주소 (로그인 리디렉션·Secure 쿠키) |
| `DATA_GO_KR_KEY` | 정부24 혜택 가져오기 도구용 (서버 실행에는 불필요) |

## 화면

하단 탭 3개로 구성됩니다.

- **홈 (스토리 피드)** — 혜택 1개 = 3장: ① 금액·신청 기간 ② 추천 이유·핵심 조건 ③ 판정·다음 행동.
  탭으로 넘기기, 길게 눌러 일시정지, 6초 자동 넘김. 분야 탭(주거·자산형성·취업·창업·교육·출산·육아·돌봄 등)으로 거르고,
  입력한 정보와 관심 분야에 맞는 혜택을 먼저 보여줍니다.
- **챗봇** — 대화로 정보 입력 → 판정 → 쉬운 설명. 📷 버튼으로 SNS 지원금 캡처를 올리면 공식 데이터와 항목별로 대조합니다.
- **내 정보** — 로그인 상태, 내가 알려준 정보(항목별 수정·모두 지우기·동의 철회), ♥ 저장한 혜택.
- **혜택 상세 시트** — 조건별 판정과 원문 근거, '확인했어요' 직접 확인, 대안 혜택, 서류·발급처, 단계별 신청 방법,
  마감 알림(.ics), 공식 신청 사이트 이동(대리 신청 없음), 공식 출처 링크.

## 챗봇 흐름

1. **개인정보 수집·이용 동의** — 비로그인은 챗봇 첫 카드에서, 로그인은 로그인 직후 동의 화면(`/consent`)에서 받습니다.
   동의 일시·처리방침 버전(`PRIVACY_VERSION`)을 기록하고, 동의 전에는 서버가 `/api/chat`을 거부합니다.
2. **공통 기본정보 Q1~Q7** (한 번에 한 문항): 출생연월 → 시·도 → 함께 사는 사람 → 주거 형태 → 월평균 소득(구간 선택 가능)
   → 현재 활동(복수) → 관심 분야(복수)
3. **필요한 것만 추가 질문** — 관심 분야 혜택의 판정에 아직 비어 있는 정보만 묻고, 활동별 분기 질문
   (학적·학자금 지원구간·취업 준비 기간·근무 형태·사업자등록·복무 형태)은 해당하는 사람에게만 묻습니다 (`fields.py`의 `when`).
4. **결과** — 신청 조건 충족 / 추가 자격 확인 필요 / 신청 조건 불충족. 관심 분야 혜택 먼저, 카드마다 조건별 상태와 근거.

- 버튼(선택지) 답은 AI 없이 바로 반영 (`app/answers.py`), 자유 문장은 Gemini가 추출 — 말하지 않은 값은 추정하지 않습니다.
- 소득을 구간으로 답하면 구간 양 끝으로 판정합니다. 둘 다 충족/불충족이면 확정, 기준에 걸치면 '확인 필요'.

## 구조

```
app/main.py            FastAPI: 피드·챗봇·SNS 검증·동의·내 정보·계정 API
app/engine.py          자격 판정 엔진 (조건 순차 판정, 계산식·원문 근거, 다음 질문 선택)
app/fields.py          사용자 정보 항목·질문 문구·선택지·분기 조건, 기준중위소득
app/answers.py         선택지 답 직접 처리 (AI 미사용)
app/llm.py             Gemini: 정보 추출 · 범주형 조건 판단 · 결과 설명 · SNS 캡처 검증
app/gemini.py          Gemini 공통 호출 (JSON 스키마 응답, 예비 모델 전환, 요청당 시간 예산)
app/rule_extract.py    API 키가 없거나 AI 실패 시 쓰는 규칙 기반 추출
app/auth.py            카카오·구글 OAuth, 로그인 직후 동의 화면
app/store.py           Neon Postgres: 대화 세션(chat_sessions) · 계정 저장 정보(user_data)
app/schema.py          혜택(공고문) 구조화 스키마
data/benefits/         직접 정리한 혜택 20개 (공식 자료와 대조, 출처 링크 포함)
data/benefits_gov24/   정부24 공공데이터에서 가져온 혜택 100개
static/                웹 화면 (index · login · consent · privacy)
tools/import_gov24.py  정부24 '대한민국 공공서비스(혜택) 정보' API → 혜택 JSON
tools/polish_benefits.py  가져온 혜택의 긴 원문을 읽기 쉬운 문구로 정리 (원문에 없는 숫자는 거부)
tools/ingest_notice.py 공고문(PDF·HWPX·HTML·이미지) → 혜택 JSON 변환
docs/                  배포 가이드, 챗봇 말투 가이드
tests/                 pytest (판정 엔진·동의 흐름·로그인·데이터 품질·AI 폴백 등)
```

## API

| 경로 | 설명 |
|---|---|
| `POST /api/feed` | 맞춤 스토리 피드 |
| `POST /api/chat` | 대화 진단 (동의 필요) |
| `GET /api/state` | 현재 대화 상태 (피드 → 챗봇 이어가기) |
| `POST /api/verify` | SNS 캡처 검증 (AI 모드) |
| `POST /api/confirm` | '확인 필요' 조건을 사용자가 직접 확인 처리 |
| `POST /api/consent` | 개인정보 수집·이용 동의 / 거부(철회 시 정보 삭제) |
| `POST /api/profile/ask` · `DELETE /api/profile` | 내 정보 항목 다시 묻기 · 모두 지우기 |
| `GET /api/ics/{id}` | 마감 알림 캘린더 파일 |
| `GET /auth/{kakao\|google}/login` · `GET /auth/{provider}/callback` | 소셜 로그인 |
| `GET /consent` · `POST /api/login-consent` | 로그인 직후 동의 화면 |
| `GET /api/me` · `POST /auth/logout` | 로그인 상태 · 로그아웃 |
| `POST /api/account/resume` · `POST /api/account/saved` · `DELETE /api/account/data` | 저장된 정보로 이어서 진단 · ♥ 저장 동기화 · 계정 정보 삭제 |

## 혜택 데이터

- **직접 정리 20개** (`data/benefits/`): 정책브리핑·부처 누리집·복지로 공식 자료와 대조해 구조화. 혜택마다 출처 링크와 대조일 기록.
  확인하지 못한 세부 기준은 지어내지 않고 '직접 확인' 조건으로 둡니다.
- **정부24 100개** (`data/benefits_gov24/`): 청년 대상 30개 + 전국 단위 주요 혜택 70개.
  자동 판정에는 나이 범위와 지자체 거주 지역만 쓰고, 나머지 조건은 공고 원문을 '직접 확인'으로 보여줍니다.
  아동 대상 사업의 연령은 신청자(보호자)가 아닌 대상 아동 기준이라 직접 확인으로 처리합니다. `BENEFIT_GOV24=0`이면 끕니다.
- `data_status`: `sample`(공식 출처 기반, 사람 검수 전) / `verified`(공고문 원문과 대조 검수 완료).
- 기준중위소득(`app/fields.py`)은 2026년 값이며 매년 갱신이 필요합니다.

```bash
.venv/bin/python -m tools.import_gov24 --dry-run         # 청년 대상 후보 보기
.venv/bin/python -m tools.import_gov24 --all --limit 60  # 전국 단위 인기 혜택 가져오기
.venv/bin/python -m tools.polish_benefits                # 가져온 혜택 문구 정리
```

## 개인정보

- 판정에 필요한 항목만 수집하고 대화 원문은 저장하지 않습니다. 이름·주민등록번호·전화번호·상세 주소는 받지 않습니다.
- 대화 정보는 마지막 요청 후 2시간, 계정에 저장한 정보(선택 동의)는 마지막 수정 후 90일이 지나면 삭제됩니다.
- 소셜 로그인 식별자는 해시로만 저장하고, 로그인 쿠키는 서명·HttpOnly·SameSite를 적용합니다.
- `/api/debug/sessions`는 `BENEFIT_DEBUG=1`일 때만 열리는 개발용 경로입니다. 배포 환경에는 절대 켜지 마세요.
- 처리방침 전문: `/privacy`

## 배포

Vercel(서버리스) + Neon Postgres. 단계별 방법은 [docs/deploy_vercel.md](docs/deploy_vercel.md).

## AI 사용 방식

- 기본 모델 `gemini-3.5-flash-lite`, SNS 검증은 `gemini-3.8-flash`. 붐비면 예비 모델로 넘어가고 요청당 45초 예산 안에서만 기다립니다.
- AI 응답은 JSON 스키마로 형식을 강제하고, 실패하면 규칙 판정으로 자동 전환합니다. `BENEFIT_MODE=rule`로 규칙 모드를 강제할 수 있습니다.

기획 시나리오(사회초년생 이서연)는 `tests/test_engine.py::test_user_scenario_seoyeon`으로 자동 검증합니다.
