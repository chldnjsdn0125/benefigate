"""Gemini API 공통 호출 (서비스 llm.py · 공고 변환 tools/ingest_notice.py 가 함께 사용).

키: .env 의 GEMINI_API_KEY (Google AI Studio > Get API key). GOOGLE_API_KEY 도 인식.
모델: BENEFIT_MODEL(기본 gemini-3.5-flash-lite), 이미지 검증 BENEFIT_VISION_MODEL(기본 gemini-3.8-flash).
붐비거나 느리면 BENEFIT_FALLBACK_MODELS 순서로 넘어간다.
"""
from __future__ import annotations

import contextvars
import copy
import os
import time

from pydantic import BaseModel

MODEL = os.environ.get("BENEFIT_MODEL", "gemini-3.5-flash-lite")  # 빠르고 안정적 (추출·판정·설명)
VISION_MODEL = os.environ.get("BENEFIT_VISION_MODEL", "gemini-3.8-flash")  # 이미지 검증은 상위 모델 먼저
# 기본 모델이 붐비거나(503) 한도 초과(429)·사용 불가(404)일 때 차례로 시도할 예비 모델
FALLBACK_MODELS = [m.strip() for m in os.environ.get(
    "BENEFIT_FALLBACK_MODELS", "gemini-3.8-flash,gemini-3.5-flash-lite,gemini-3.6-flash").split(",") if m.strip()]
RETRY_STATUS = {404, 429, 500, 502, 503, 504}
THINKING_LEVEL = os.environ.get("BENEFIT_THINKING", "LOW")  # 응답 속도 우선 (MINIMAL/LOW/MEDIUM/HIGH)

# 요청 하나의 시간 예산 — 서버리스 함수 제한(60초)을 넘지 않도록, 모든 Gemini 호출이 이 마감 안에서만 기다린다
_deadline: contextvars.ContextVar[float | None] = contextvars.ContextVar("gemini_deadline", default=None)


def set_deadline(seconds: float) -> None:
    _deadline.set(time.monotonic() + seconds)


def remaining() -> float | None:
    dl = _deadline.get()
    return None if dl is None else dl - time.monotonic()
API_KEY = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")

_client = None


def available() -> bool:
    return bool(API_KEY)


def client():
    global _client
    if _client is None:
        if not API_KEY:
            raise RuntimeError("GEMINI_API_KEY가 설정되지 않았어요.")
        from google import genai

        _client = genai.Client(api_key=API_KEY)
    return _client


def json_schema(model: type[BaseModel]) -> dict:
    """Pydantic 스키마 → Gemini 응답 스키마. 중첩 모델($ref)을 펼치고 불필요한 title을 뺀다."""
    schema = model.model_json_schema()
    defs = schema.pop("$defs", {})

    def walk(node, in_properties=False):
        if isinstance(node, dict):
            if "$ref" in node:
                return walk(copy.deepcopy(defs[node["$ref"].rsplit("/", 1)[-1]]))
            out = {}
            for k, v in node.items():
                if k == "title" and not in_properties and isinstance(v, str):
                    continue  # 스키마 메타데이터 title만 제거 (필드 이름이 title인 경우는 유지)
                out[k] = walk(v, in_properties=(k == "properties"))
            return out
        if isinstance(node, list):
            return [walk(x) for x in node]
        return node

    return walk(schema)


def image_part(data: bytes, mime_type: str):
    from google.genai import types

    return types.Part.from_bytes(data=data, mime_type=mime_type)


def generate(system: str, contents: list, schema: type[BaseModel] | None = None,
             temperature: float = 0.2, model: str | None = None, timeout_s: float = 25):
    """schema가 있으면 JSON 모드로 받아 Pydantic 객체로 검증해서 돌려주고, 없으면 텍스트를 돌려준다.

    한 모델에 오래 매달리지 않는다: 모델마다 timeout_s 안에 답이 없거나 붐비면(503 등) 다음 예비 모델로.
    전부 실패하면 예외 → 호출한 쪽이 규칙 판정으로 폴백.
    """
    from google.genai import errors, types

    base = {"system_instruction": system, "temperature": temperature}
    if schema is not None:
        base.update(response_mime_type="application/json", response_json_schema=json_schema(schema))
    models = list(dict.fromkeys([model or MODEL, *FALLBACK_MODELS]))
    last: Exception | None = None
    thinking = bool(THINKING_LEVEL)
    i = 0
    while i < len(models):
        m = models[i]
        rem = remaining()
        if rem is not None and rem < 5:  # 남은 시간이 없으면 더 기다리지 않고 포기 → 호출한 쪽이 규칙으로 폴백
            last = TimeoutError("요청 시간 예산을 다 썼어요")
            break
        wait = timeout_s if rem is None else min(timeout_s, rem - 2)
        cfg = dict(base, http_options=types.HttpOptions(  # SDK 내부 재시도는 끄고 시간 제한
            timeout=int(wait * 1000), retry_options=types.HttpRetryOptions(attempts=1)))
        if thinking:
            cfg["thinking_config"] = types.ThinkingConfig(thinking_level=THINKING_LEVEL)
        try:
            resp = client().models.generate_content(model=m, contents=contents,
                                                    config=types.GenerateContentConfig(**cfg))
        except errors.APIError as e:
            code = getattr(e, "code", None)
            if code == 400 and thinking and "think" in str(e).lower():
                thinking = False  # 이 모델이 생각 수준 설정을 지원하지 않으면 빼고 다시
                continue
            if code in RETRY_STATUS:
                last, i = e, i + 1
                continue
            raise
        except Exception as e:  # noqa: BLE001 — 시간 초과·연결 오류도 다음 모델로
            last, i = e, i + 1
            continue
        text = (resp.text or "").strip()
        if not text:
            reason = resp.candidates[0].finish_reason if resp.candidates else "응답 없음"
            raise RuntimeError(f"Gemini가 빈 응답을 보냈어요 ({reason}). 안전 필터에 걸렸을 수 있어요.")
        return schema.model_validate_json(text) if schema is not None else text
    raise RuntimeError(f"Gemini 응답을 받지 못했어요 ({', '.join(models)}): {last}")
