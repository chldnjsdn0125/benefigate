"""프로젝트 루트의 .env를 읽어 환경변수로 등록한다 (API 키 등).

이미 터미널에서 export한 값이 있으면 그 값을 우선한다 (override=False).
"""
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=False)
