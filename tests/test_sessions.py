"""서버리스(Vercel)처럼 요청마다 세션을 DB에서 읽고 쓰는 상황을 흉내 내서, 대화가 이어지는지 확인.

MemorySessions는 객체를 그대로 들고 있어서 '저장을 빼먹은 곳'이 드러나지 않는다.
여기서는 매번 JSON으로 저장했다가 새 객체로 읽어서, 각 요청이 끝날 때 꼭 저장하는지 검증한다.
"""
import json
import os

os.environ["BENEFIT_MODE"] = "rule"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from conftest import start  # noqa: E402

from app import main, store  # noqa: E402


class JsonSessions:
    def __init__(self):
        self.rows = {}

    def get(self, sid):
        return store._load(json.loads(self.rows[sid])) if sid in self.rows else None

    def put(self, sid, s):
        self.rows[sid] = json.dumps(store._dump(s), ensure_ascii=False)

    def delete(self, sid):
        self.rows.pop(sid, None)

    def items(self):
        return [(k, self.get(k)) for k in self.rows]


@pytest.fixture
def db(monkeypatch):
    j = JsonSessions()
    monkeypatch.setattr(main, "SESSIONS", j)
    return j


def test_conversation_survives_serverless_round_trips(db):
    c = TestClient(main.app)
    r = c.post("/api/chat", json={"session_id": start(c), "message": "26살이고 서울 월세 살아요. 월 230 벌어요"}).json()
    sid = r["session_id"]
    assert r["questions"]  # 다음 질문이 있음

    r = c.post("/api/chat", json={"session_id": sid, "message": "혼자 살아요"}).json()
    fields = {p["field"] for p in r["profile"]}
    assert {"age", "monthly_income", "living_with_parents"} <= fields   # 이전 요청 정보가 이어짐

    r = c.post("/api/chat", json={"session_id": sid, "message": "", "force_result": True}).json()
    assert r["final"] is True
    future = next(b for b in r["benefits"] if b["id"] == "youth_future_savings")
    assert future["overall"] == "CHECK_REQUIRED"

    for no in [x["no"] for x in future["results"] if x["verdict"] == "CHECK_REQUIRED"]:  # 직접 확인할 조건 모두 '확인했어요'
        r = c.post("/api/confirm", json={"session_id": sid, "benefit_id": "youth_future_savings", "no": no}).json()
    assert next(b for b in r["benefits"] if b["id"] == "youth_future_savings")["overall"] == "PASS"

    st = c.get(f"/api/state?session_id={sid}").json()   # 다른 '서버'가 받아도 최종 판정·확인 기록 유지
    assert st["final"] is True
    assert next(b for b in st["benefits"] if b["id"] == "youth_future_savings")["overall"] == "PASS"

    feed = c.post("/api/feed", json={"session_id": sid}).json()
    assert "youth_monthly_rent" not in [s["id"] for s in feed["stories"]]   # 피드도 같은 세션 기준


def test_raw_messages_are_not_stored(db):
    c = TestClient(main.app)
    sid = c.post("/api/chat", json={"session_id": start(c), "message": "26살이고 월세 살아요"}).json()["session_id"]
    saved = json.loads(db.rows[sid])
    assert "user_messages" not in saved and saved["profile"]["age"] == 26


def test_unknown_or_expired_session_starts_fresh(db):
    c = TestClient(main.app)
    # 만료됐거나 모르는 세션 → 새 세션으로 시작하지만, 동의 전이라 개인정보 질문은 하지 않음
    r = c.post("/api/chat", json={"session_id": "expired-or-fake", "message": "27살이에요"})
    assert r.status_code == 403 and "동의" in r.json()["detail"]
    assert c.post("/api/confirm", json={"session_id": "nope", "benefit_id": "x", "no": 1}).status_code == 404


def test_reset_deletes_session(db):
    c = TestClient(main.app)
    sid = c.post("/api/chat", json={"session_id": start(c), "message": "27살이에요"}).json()["session_id"]
    c.post("/api/reset", json={"session_id": sid})
    assert sid not in db.rows
