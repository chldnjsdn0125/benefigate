"""테스트는 실제 외부 서비스(Neon DB, Gemini)에 붙지 않는다.
.env 를 읽기 전에 빈 값으로 먼저 정해 두면 python-dotenv(override=False)가 덮어쓰지 않는다."""
import os

os.environ["DATABASE_URL"] = ""
os.environ["GEMINI_API_KEY"] = ""
os.environ["BENEFIT_MODE"] = "rule"
