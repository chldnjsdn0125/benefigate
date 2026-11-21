# benefigate — 정부 혜택 길잡이 AI (프로토타입)

사용자가 대화로 상황을 말하면 정부 혜택 공고문의 자격 조건과 하나씩 비교해 **충족 / 확인 필요 / 미충족**을 이유와 함께 보여주고, 신청 준비물과 단계별 신청 방법까지 안내하는 서비스. 핵심 대상: 만 19~34세 청년.

## 실행

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt   # 또는 npm run setup
cp .env.example .env                # .env 에 GEMINI_API_KEY 입력 (비워두면 규칙 판정 모드)
.venv/bin/uvicorn app.main:app --reload
# → http://localhost:8000
```

테스트: `.venv/bin/python -m pytest -q tests`

> API 키는 `.env`에만 두세요. `.env`는 `.gitignore`로 커밋에서 제외돼요. 셸 전역(`~/.zshrc`)에 넣으면 다른 도구도 그 키를 쓰게 되니 프로젝트 `.env`에만 두세요.

## 화면 구성

- **메인 = 스토리형 혜택 피드**: 상단 트레이(혜택 동그라미, 안 본 건 그라데이션 링)와 스토리 뷰어. 혜택 1개 = 3장(① 금액·마감 ② 추천 이유·주요 조건 판정 ③ 종합 판정·진단/상세). 오른쪽 탭 다음·왼쪽 탭 이전·길게 눌러 일시정지·좌우 스와이프로 혜택 이동·6초 자동 넘김(모션 줄이기 설정이면 수동).
- **오른쪽 아래 챗봇 런처**: 누르면 챗봇이 아래에서 올라온다(모바일은 전체 화면).
  - 대화로 상황 입력 → AI 추출·역질문 → Python 조건 판정 → AI가 결과를 쉬운 말로 설명
  - 📷 버튼으로 SNS 캡처 첨부 → AI가 공식 공고 데이터와 항목별 대조 → Python 개인 진단
  - 챗봇을 닫으면 대화로 바뀐 내 정보로 피드를 다시 골라준다.
- **상세 시트**: 실질 수혜자, 조건 순차 판정(원문 근거·확인 완료), 대안 혜택, 서류·발급처, 단계별 신청, 마감 알림, 신청 바로가기.

| API | 용도 |
|---|---|
| `POST /api/feed` | 맞춤 피드 (탈락 혜택 제외, 관심분야·주거형태 순, 챗봇 최종 판정과 같은 결과) |
| `POST /api/chat` | 대화 진단 |
| `POST /api/verify` | SNS 캡처 검증 (AI 모드 전용, 등록된 공고와만 대조 — 못 찾으면 '확인 불가') |
| `GET /api/state` | 피드 → 챗봇 진단 이어가기 |
| `POST /api/confirm` | '확인 필요' 조건 직접 확인 처리 |

예시 이미지: `static/samples/sns_youth_rent.png` (금액·나이·소득·기간을 일부러 공식 공고와 다르게 만든 테스트용 게시글).

## 구조

```
data/benefits/*.json     혜택 1개 = JSON 1개 (공고문 구조화 결과, app/schema.py 스키마)
app/schema.py            공고문 구조화 스키마 (조건·원문·수혜자·서류·절차·기간·대안)
app/fields.py            사용자 프로필 슬롯 + 질문 문구 + 파생값(소득 → 기준중위소득 %)
app/engine.py            조건 순차 판정 (연속형 = Python 조건문)
app/llm.py               Gemini: ① 대화 → 프로필 JSON 추출 ② 범주형 조건 판정 ③ 결과 설명 ④ SNS 캡처 검증
app/gemini.py            Gemini API 공통 호출 (JSON 스키마 응답, 이미지·PDF 첨부)
app/rule_extract.py      API 키 없을 때 쓰는 정규식 추출기 (폴백)
app/main.py              FastAPI: /api/chat, /api/ics/{id}
static/                  웹 UI (채팅 + 혜택 카드 + 상세)
tools/ingest_notice.py   공고문(PDF·HWPX·HTML·이미지) → 혜택 JSON 변환기
docs/tone_guide.md       챗봇 말투 가이드
```

## 챗봇 흐름 (개인정보 동의 → 기본정보 → 분기 → 관심 분야 → 추천)

1. **개인정보 수집·이용 동의 (필수)** — 챗봇 첫 진입 시 안내 카드. '동의하고 시작하기'를 눌러야 질문 시작 (서버도 동의 전 `/api/chat`을 403으로 거부).
   동의 일시·처리방침 버전(`PRIVACY_VERSION`)을 기록. 거부하면 둘러보기·SNS 검증만. 처리방침 전문: `/privacy`
2. **공통 기본정보 Q1~Q7** (한 번에 하나, 답한 건 건너뜀): 출생연월(연·월 선택) → 시·도 → 함께 사는 사람 → 주거 형태 → 월평균 소득(구간 선택 가능) → 현재 활동(복수) → 관심 혜택(복수)
3. **추가 질문은 필요한 것만**: 관심 분야 혜택의 자격 조건이 요구하는 빈칸만 묻고, 활동별 분기 질문(학적·취업 준비 기간·근무 형태·사업자등록·복무 형태)은
   해당 활동을 고른 사람에게, 그리고 혜택 조건이 그 정보를 쓸 때만 물음 (`fields.py`의 `when`)
4. **추천 결과**: 신청 조건 충족 / 추가 자격 확인 필요 / 신청 조건 불충족 — 관심 분야 혜택 먼저, 카드마다 근거·지원 내용·신청 기간
5. **내 정보(설정)**: 항목별 '수정'(다시 답하면 재분석), 모두 지우기, 동의 철회, (로그인 시) 계정 저장 삭제

- 버튼(선택지) 답은 AI 없이 바로 반영 (`app/answers.py`), 자유 입력은 Gemini가 추출 — 말하지 않은 값은 추정하지 않음
- 소득을 구간으로 답하면 구간 양 끝으로 판정: 둘 다 충족/불충족이면 확정, 기준에 걸치면 '확인 필요'

## 기획안 → 구현 매핑

| 기획 기술 항목 | 구현 |
|---|---|
| 1. 공고문 구조화(JSON) | `tools/ingest_notice.py`: PDF는 pdfplumber(표 포함), HWPX는 ZIP 내부 XML 파싱, HTML은 BeautifulSoup, 이미지는 Gemini가 직접 읽음. `--native`로 PDF 원본을 Gemini에 그대로 전달 가능. 출력은 `Benefit` 스키마로 검증됨 |
| 2. LLM + Python 역질문 | LLM이 발화를 `ProfileUpdate` JSON으로 추출 → Python이 **아직 탈락하지 않은 혜택**에 필요한 빈(None) 필드를 찾아 질문 순서대로 최대 2개씩 되물음. "모름" → `UNKNOWN` → 확인 필요 |
| 3. 연속형/범주형 처리 | 연속형(나이·소득·보증금·재산)은 `engine._numeric` 조건문. 범주형(동거·무주택·세대주·취업상태)·manual 조건은 최종 판정 시 Gemini가 발화 맥락까지 보고 판정, 키가 없으면 값 일치 규칙으로 판정 |
| 4. 말투 가이드 | `docs/tone_guide.md`, `PASS→충족 / FAIL→미충족 / CHECK_REQUIRED→확인 필요` |

기능 명세 대응: 상황 입력 챗봇 · 혜택 후보 목록 · 실질 수혜자 표시 · 조건 순차 판정(번호 + 종합 결과) · 원문 근거 보기 · 확인 방법 안내 · 신청 준비물/발급처 · 단계별 신청 방법 · 신청 바로가기(이동만, 대리 신청 없음) · 마감 알림(.ics, 마감 3일 전 알람) · 다른 혜택 제안(대안 카드) · '확인 완료'(확인 필요 조건을 사용자가 직접 확인 → 충족(직접 확인)) · 카테고리 필터. 공공데이터 연동(B2B)은 미구현.

기획 시나리오(사회초년생 이서연)는 `tests/test_engine.py::test_user_scenario_seoyeon` 으로 자동 검증된다.

### 설계 포인트
- **자가 신고값의 경계 처리**: 소득처럼 어림잡아 답하는 값은 기준값 ±`margin_pct` 이내면 충족/미충족 대신 *확인 필요*로 판정해 "정말 되는지"를 과장하지 않음.
- **판정 투명성**: 소득 % 조건은 `월 220만원 ÷ 1인 기준중위소득 256.4만원` 처럼 계산식을 같이 표시.
- **혜택 추가 = JSON 추가**: 엔진 코드 수정 없이 `data/benefits/`에 파일만 넣으면 됨.

## 배포 (Vercel + Neon)

Vercel(서버리스)에 올리고, 진행 중인 대화는 Neon `chat_sessions` 테이블(2시간 만료)에 둬요. 단계별 방법·환경변수·점검표: [docs/deploy_vercel.md](docs/deploy_vercel.md)

## 로그인 (카카오 · 구글 SSO)

- 화면: `/login` · 자체 회원가입/비밀번호 없음. 로그인 없이도 서비스는 그대로 쓸 수 있어요.
- 받는 정보: **이름(닉네임)만**. 이메일·전화번호는 요청하지 않아요.
- 저장 위치: DB 없이 서명된 쿠키(`hg_session`, 7일)에 제공자·고유 ID·이름만. 대화의 소득·주거 정보와는 연결하지 않아요.
- 설정: `.env.example`의 `SESSION_SECRET`, `KAKAO_REST_API_KEY`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` 참고.
  키가 없으면 버튼을 눌렀을 때 "설정되지 않았어요" 안내가 떠요.
- 리디렉션 URI(콘솔에 등록): `http://localhost:8000/auth/kakao/callback`, `http://localhost:8000/auth/google/callback`
  배포할 땐 `PUBLIC_BASE_URL`을 넣고 같은 주소로 콘솔에도 등록하세요.

| 경로 | 설명 |
|---|---|
| `GET /auth/{kakao|google}/login?next=/` | 동의 화면으로 이동 (state로 CSRF 방지) |
| `GET /auth/{provider}/callback` | 코드 → 토큰 → 이름 조회 → 쿠키 저장 → `next`로 이동 |
| `GET /api/me` | 로그인 상태 `{user: {name, provider} | null}` |
| `POST /auth/logout` | 로그아웃 |
| `POST /api/account/consent` | 내 정보 저장 동의/거부 |
| `POST /api/account/resume` | 저장된 내 정보로 새 대화 시작 (이어서 진단) |
| `POST /api/account/saved` | ♥ 저장 목록 동기화 |
| `DELETE /api/account/data` | 계정에 저장된 정보 전부 삭제 |

**로그인 사용자 데이터 (Neon Postgres, `DATABASE_URL`)** — `app/store.py`
- 저장 동의한 사용자만: 대화에서 정리한 정보 칸 + '확인했어요' 기록. 대화 원문은 저장 안 함
- ♥ 저장 목록은 혜택 id라 동의와 무관하게 동기화 (다른 기기에서도 보임)
- 카카오/구글 ID 원문 대신 해시로 저장, 마지막 수정 후 90일 지나면 서버 시작 시 자동 삭제
- 테이블(`user_data`)은 서버가 처음 켜질 때 자동 생성. `DATABASE_URL`이 없거나 연결 실패하면 저장 기능만 꺼짐

## 주의 (꼭 읽기)
- `data/benefits/`의 7개 혜택(청년월세, 서울시 청년월세, 청년 보증부월세대출, 청년 버팀목전세, 청년도약계좌, 청년내일저축계좌, 국민취업지원제도)은 **프로토타입용 샘플 요약**이다. 금액·기준·기간·원문 문장은 실제 공고문과 다를 수 있으며, `예시 일정` 표시된 신청 기간은 임의 값이다. 실제 공고문을 `tools/ingest_notice.py`로 변환하고 사람이 대조 검수한 뒤 `data_status: "verified"`로 바꿔야 한다.
- 기준중위소득(`app/fields.py`)은 2026년 값 기준이며 매년 갱신 필요. 공식 '소득인정액'은 재산 환산 등이 포함되어 단순 월소득 비교와 다르다 → 경계값을 *확인 필요*로 두는 이유.
- 세션은 서버 메모리에 저장된다 (재시작 시 사라짐). 실제 서비스에서는 개인정보 저장 정책을 별도로 정해야 함.
- 모델: Gemini `gemini-3.5-flash-lite`(추출·판정·설명, 빠름), SNS 검증은 `gemini-3.8-flash` 먼저. 붐비면 예비 모델로 넘어가고, 요청당 45초 예산 안에서만 기다림. LLM 호출이 실패하면 규칙 판정으로 자동 폴백. `BENEFIT_MODE=rule`로 강제 규칙 모드.
