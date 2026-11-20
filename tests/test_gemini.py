"""Gemini 연동 테스트 — 실제 API는 호출하지 않고 gemini.generate를 가짜로 바꿔 확인."""
import os

os.environ["BENEFIT_MODE"] = "rule"

from app import gemini, llm  # noqa: E402
from app.schema import Benefit  # noqa: E402


def _no_refs(node):
    if isinstance(node, dict):
        return "$ref" not in node and all(_no_refs(v) for v in node.values())
    if isinstance(node, list):
        return all(_no_refs(v) for v in node)
    return True


def test_response_schemas_have_no_refs():
    # 중첩 모델(Claim, Judgment, Condition…)이 펼쳐져서 Gemini가 받을 수 있는 형태인지
    for model in (llm.ProfileUpdate, llm.Judgments, llm.PostCheck, Benefit):
        s = gemini.json_schema(model)
        assert _no_refs(s) and "$defs" not in s and s["type"] == "object"


def test_extract_uses_gemini_and_splits_fields(monkeypatch):
    monkeypatch.setattr(llm, "USE_LLM", True)
    monkeypatch.setattr(llm.gemini, "generate", lambda system, contents, schema=None, **k: schema(
        age=26, housing_type="월세", unknown_fields=["assets", "없는필드"], wants_result=True, facts=["군필"]))
    out = llm.extract("26살 월세요", [], {})
    assert out["updates"] == {"age": 26, "housing_type": "월세"}
    assert out["unknown_fields"] == ["assets"] and out["wants_result"] is True and out["facts"] == ["군필"]


def test_extract_falls_back_to_rules_when_gemini_fails(monkeypatch):
    monkeypatch.setattr(llm, "USE_LLM", True)

    def boom(*a, **k):
        raise RuntimeError("quota exceeded")
    monkeypatch.setattr(llm.gemini, "generate", boom)
    assert llm.extract("27살이에요", ["age"], {})["updates"]["age"] == 27


def test_judge_drops_unknown_keys(monkeypatch):
    monkeypatch.setattr(llm, "USE_LLM", True)
    monkeypatch.setattr(llm.gemini, "generate", lambda *a, **k: llm.Judgments(items=[
        llm.Judgment(key="a:1", verdict="PASS", reason="충족해요."),
        llm.Judgment(key="지어낸키", verdict="FAIL", reason="x")]))
    out = llm.judge([{"key": "a:1", "rule": "무주택"}], {}, [], [])
    assert out == {"a:1": {"verdict": "PASS", "reason": "충족해요."}}


def test_busy_model_falls_through_to_backup(monkeypatch):
    """기본 모델이 503(붐빔)이면 SDK 재시도 없이 바로 예비 모델로 넘어간다."""
    from types import SimpleNamespace

    from google.genai import errors
    calls = []

    class FakeModels:
        def generate_content(self, model, contents, config):
            calls.append(model)
            assert config.http_options.retry_options.attempts == 1 and config.http_options.timeout > 0
            if model == "busy-model":
                raise errors.ServerError(503, {"error": {"code": 503, "message": "high demand", "status": "UNAVAILABLE"}})
            return SimpleNamespace(text='{"items": []}', candidates=[])

    monkeypatch.setattr(gemini, "client", lambda: SimpleNamespace(models=FakeModels()))
    monkeypatch.setattr(gemini, "FALLBACK_MODELS", ["backup-model"])
    out = gemini.generate("sys", ["hi"], llm.Judgments, model="busy-model", timeout_s=5)
    assert out.items == [] and calls == ["busy-model", "backup-model"]


def test_rule_parses_han_dal_income():
    from app.rule_extract import extract
    assert extract("편의점 알바로 한 달 140 벌어요", [])["updates"]["monthly_income"] == 140


def test_no_call_when_time_budget_is_spent(monkeypatch):
    """요청 시간 예산을 다 쓰면 Gemini를 부르지 않고 바로 실패 → 호출한 쪽이 규칙 판정으로 폴백."""
    import pytest

    def never(*a, **k):
        raise AssertionError("시간 예산이 없는데 호출하면 안 돼요")
    monkeypatch.setattr(gemini, "client", never)
    gemini.set_deadline(1)
    try:
        with pytest.raises(RuntimeError):
            gemini.generate("sys", ["hi"], llm.Judgments)
    finally:
        gemini._deadline.set(None)
