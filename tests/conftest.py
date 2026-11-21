"""테스트는 실제 외부 서비스(Neon DB, Gemini)에 붙지 않는다.
.env 를 읽기 전에 빈 값으로 먼저 정해 두면 python-dotenv(override=False)가 덮어쓰지 않는다."""
import os

os.environ["DATABASE_URL"] = ""
os.environ["GEMINI_API_KEY"] = ""
os.environ["BENEFIT_MODE"] = "rule"
os.environ["BENEFIT_GOV24"] = "0"  # 판정 테스트는 손으로 정리한 20개 기준 (정부24 파일은 test_gov24에서 따로 검사)


def start(client) -> str:
    """개인정보 수집·이용에 동의하고 대화를 시작한다 (동의 전에는 개인정보 질문·분석을 하지 않음)."""
    return client.post("/api/consent", json={"agree": True}).json()["session_id"]
