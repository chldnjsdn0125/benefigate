"""로그인 사용자 데이터 저장소 (Neon Postgres).

저장하는 것 (사용자가 '저장할게요'에 동의했을 때만 profile·confirmed 저장)
  - profile   : 대화에서 뽑은 내 정보 칸 (나이·주거·소득 등). 대화 원문은 저장하지 않음
  - confirmed : '확인했어요' 누른 조건 목록
  - saved     : ♥ 저장한 혜택 id 목록 (개인정보 아님 → 동의와 무관하게 동기화)
보호 장치
  - 카카오/구글 고유 ID 원문 대신 해시(user_key)로만 저장
  - 마지막 수정 후 DATA_RETENTION_DAYS(기본 90일) 지나면 자동 삭제
  - DATABASE_URL이 없으면 저장 기능만 꺼지고 서비스는 그대로 동작
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
from datetime import datetime, timezone

log = logging.getLogger(__name__)

RETENTION_DAYS = int(os.getenv("DATA_RETENTION_DAYS", "90"))
COLUMNS = ("profile", "confirmed", "saved")
SCALARS = ("policy_version", "agreed_at", "agreed_version")

SCHEMA = """
CREATE TABLE IF NOT EXISTS user_data (
    user_key     TEXT PRIMARY KEY,                 -- sha256(제공자:고유ID)
    profile      JSONB NOT NULL DEFAULT '{}'::jsonb,
    confirmed    JSONB NOT NULL DEFAULT '[]'::jsonb,
    saved        JSONB NOT NULL DEFAULT '[]'::jsonb,
    consented_at TIMESTAMPTZ,                      -- 내 정보 저장 동의 시각 (NULL = 미동의)
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS user_data_updated_at ON user_data (updated_at);
ALTER TABLE user_data ADD COLUMN IF NOT EXISTS policy_version TEXT;   -- 동의한 개인정보 처리방침 버전
ALTER TABLE user_data ADD COLUMN IF NOT EXISTS agreed_at TEXT;        -- 로그인 후 [필수] 수집·이용 동의 시각
ALTER TABLE user_data ADD COLUMN IF NOT EXISTS agreed_version TEXT;   -- 그때의 처리방침 버전 (바뀌면 다시 동의)
"""


def user_key(user: dict) -> str:
    return hashlib.sha256(f"{user['provider']}:{user['id']}".encode()).hexdigest()


class MemoryStore:
    """DB 없이 테스트할 때 쓰는 같은 인터페이스의 메모리 구현."""

    def __init__(self):
        self.rows: dict[str, dict] = {}

    def get(self, key: str) -> dict | None:
        row = self.rows.get(key)
        return json.loads(json.dumps(row, default=str)) if row else None

    def update(self, key: str, consent: bool | None = None, **fields) -> None:
        row = self.rows.setdefault(key, {"profile": {}, "confirmed": [], "saved": [], "consented_at": None})
        row.update({k: v for k, v in fields.items() if k in COLUMNS or k in SCALARS})
        if consent is not None:
            row["consented_at"] = datetime.now(timezone.utc).isoformat() if consent else None
        row["updated_at"] = datetime.now(timezone.utc).isoformat()

    def delete(self, key: str) -> None:
        self.rows.pop(key, None)

    def purge(self) -> int:
        return 0


class PostgresStore:
    def __init__(self, url: str):
        from psycopg_pool import ConnectionPool

        # Neon은 쉬고 있다가 깨어날 수 있어서 연결 확인(check) 후 사용
        self.pool = ConnectionPool(url, min_size=0, max_size=4, open=True,
                                   check=ConnectionPool.check_connection, kwargs={"connect_timeout": 10})
        with self.pool.connection() as c:
            c.execute(SCHEMA)
        import atexit

        atexit.register(self.pool.close)  # 서버 종료·재시작 때 연결 정리

    def get(self, key: str) -> dict | None:
        with self.pool.connection() as c:
            row = c.execute("SELECT profile, confirmed, saved, consented_at, updated_at, agreed_at, agreed_version "
                            "FROM user_data WHERE user_key = %s", (key,)).fetchone()
        if not row:
            return None
        return {"profile": row[0], "confirmed": row[1], "saved": row[2],
                "consented_at": row[3].isoformat() if row[3] else None, "updated_at": row[4].isoformat(),
                "agreed_at": row[5], "agreed_version": row[6]}

    def update(self, key: str, consent: bool | None = None, **fields) -> None:
        from psycopg.types.json import Jsonb

        cols = [k for k in COLUMNS if k in fields]          # 컬럼 이름은 고정 목록에서만 (SQL 주입 방지)
        scal = [k for k in SCALARS if k in fields]
        names = ["user_key", *cols, *scal]
        values = [key, *[Jsonb(fields[k]) for k in cols], *[fields[k] for k in scal]]
        sets = [f"{k} = EXCLUDED.{k}" for k in [*cols, *scal]] + ["updated_at = now()"]
        if consent is not None:
            names.append("consented_at")
            values.append(datetime.now(timezone.utc) if consent else None)
            sets.append("consented_at = EXCLUDED.consented_at")
        sql = (f"INSERT INTO user_data ({', '.join(names)}) VALUES ({', '.join(['%s'] * len(names))}) "
               f"ON CONFLICT (user_key) DO UPDATE SET {', '.join(sets)}")
        with self.pool.connection() as c:
            c.execute(sql, values)

    def delete(self, key: str) -> None:
        with self.pool.connection() as c:
            c.execute("DELETE FROM user_data WHERE user_key = %s", (key,))

    def purge(self) -> int:
        with self.pool.connection() as c:
            cur = c.execute("DELETE FROM user_data WHERE updated_at < now() - make_interval(days => %s)",
                            (RETENTION_DAYS,))
            return cur.rowcount


def _open():
    url = os.getenv("DATABASE_URL")
    if not url:
        return None
    try:
        s = PostgresStore(url)
        log.info("user_data 저장소 연결됨, %s건 보관기간 만료 삭제", s.purge())
        return s
    except Exception as e:  # noqa: BLE001 — DB 문제로 서비스 전체가 멈추지 않게
        log.error("DATABASE_URL 연결 실패 — 저장 기능 없이 실행해요: %s", e)
        return None


STORE = _open()


def available() -> bool:
    return STORE is not None


# ---------- 대화 세션 (진행 중인 대화 상태) ----------
# Vercel 같은 서버리스는 요청마다 다른 서버가 받을 수 있어서, 서버 메모리 대신 DB에 둔다.
# 저장: 정리된 정보 칸·다음 질문·판정 캐시 등. 대화 원문(user_messages)은 저장하지 않는다.
# 마지막 요청 후 SESSION_TTL_HOURS(기본 2시간)가 지나면 만료·삭제.

PRIVACY_VERSION = "2026-11-21"  # 개인정보 처리방침 버전 (바뀌면 다시 동의받음)
SESSION_TTL_HOURS = float(os.getenv("SESSION_TTL_HOURS", "2"))
SESSION_SCHEMA = """
CREATE TABLE IF NOT EXISTS chat_sessions (
    session_id TEXT PRIMARY KEY,
    data       JSONB NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS chat_sessions_updated_at ON chat_sessions (updated_at);
"""
_NOT_STORED = ("user_messages",)


def _dump(s: dict) -> dict:
    out = {k: v for k, v in s.items() if k not in _NOT_STORED}
    out["confirmed"] = sorted(s.get("confirmed", ()))
    return out


def _load(d: dict) -> dict:
    return {**d, "confirmed": set(d.get("confirmed", [])), "user_messages": []}


class MemorySessions:
    """DB가 없을 때(로컬 개발·테스트): 서버 메모리. 객체를 그대로 보관한다."""

    def __init__(self):
        self.rows: dict[str, dict] = {}

    def get(self, sid: str) -> dict | None:
        return self.rows.get(sid)

    def put(self, sid: str, s: dict) -> None:
        self.rows[sid] = s

    def delete(self, sid: str) -> None:
        self.rows.pop(sid, None)

    def items(self):
        return list(self.rows.items())


class PostgresSessions:
    def __init__(self, pool):
        self.pool = pool
        with pool.connection() as c:
            c.execute(SESSION_SCHEMA)
            c.execute("DELETE FROM chat_sessions WHERE updated_at < now() - make_interval(secs => %s)",
                      (SESSION_TTL_HOURS * 3600,))

    def get(self, sid: str) -> dict | None:
        with self.pool.connection() as c:
            row = c.execute("SELECT data FROM chat_sessions WHERE session_id = %s "
                            "AND updated_at > now() - make_interval(secs => %s)", (sid, SESSION_TTL_HOURS * 3600)).fetchone()
        return _load(row[0]) if row else None

    def put(self, sid: str, s: dict) -> None:
        from psycopg.types.json import Jsonb

        with self.pool.connection() as c:
            c.execute("INSERT INTO chat_sessions (session_id, data) VALUES (%s, %s) "
                      "ON CONFLICT (session_id) DO UPDATE SET data = EXCLUDED.data, updated_at = now()",
                      (sid, Jsonb(_dump(s))))

    def delete(self, sid: str) -> None:
        with self.pool.connection() as c:
            c.execute("DELETE FROM chat_sessions WHERE session_id = %s", (sid,))

    def items(self):
        with self.pool.connection() as c:
            rows = c.execute("SELECT session_id, data FROM chat_sessions ORDER BY updated_at DESC LIMIT 50").fetchall()
        return [(r[0], _load(r[1])) for r in rows]


def _open_sessions():
    if isinstance(STORE, PostgresStore):
        try:
            return PostgresSessions(STORE.pool)
        except Exception as e:  # noqa: BLE001
            log.error("chat_sessions 준비 실패 — 서버 메모리 세션으로 실행해요: %s", e)
    return MemorySessions()


SESSIONS = _open_sessions()
