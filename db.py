"""
db.py - 데이터베이스 접속 모듈

- Turso 접속 정보(TURSO_DATABASE_URL, TURSO_AUTH_TOKEN)가 있으면
  Turso HTTP API(/v2/pipeline)로 SQL을 실행한다.
- 접속 정보가 없으면 로컬 SQLite 파일(movie_local.db)을 사용한다. (로컬 테스트용)

두 방식 모두 SQLite 문법과 '?' 파라미터를 그대로 사용한다.
"""
import os
import sqlite3
from pathlib import Path

import requests

BASE_DIR = Path(__file__).parent
LOCAL_DB_PATH = BASE_DIR / "movie_local.db"


class DBError(Exception):
    """DB 실행 중 발생한 오류 (제약조건 위반 등)"""


# ---------------------------------------------------------------
# 접속 정보 읽기: Streamlit secrets → 환경변수 순서
# ---------------------------------------------------------------
def _get_config():
    url, token = None, None
    try:
        import streamlit as st
        url = st.secrets.get("TURSO_DATABASE_URL")
        token = st.secrets.get("TURSO_AUTH_TOKEN")
    except Exception:
        pass
    url = url or os.getenv("TURSO_DATABASE_URL")
    token = token or os.getenv("TURSO_AUTH_TOKEN")
    return url, token


# ---------------------------------------------------------------
# Turso HTTP 클라이언트
# ---------------------------------------------------------------
def _to_turso_arg(v):
    if v is None:
        return {"type": "null"}
    if isinstance(v, bool):
        return {"type": "integer", "value": str(int(v))}
    if isinstance(v, int):
        return {"type": "integer", "value": str(v)}
    if isinstance(v, float):
        return {"type": "float", "value": v}
    return {"type": "text", "value": str(v)}


def _from_turso_value(cell):
    t = cell.get("type")
    if t == "null":
        return None
    if t == "integer":
        return int(cell["value"])
    if t == "float":
        return float(cell["value"])
    return cell.get("value")


class TursoDB:
    def __init__(self, url, token):
        url = url.strip()
        if url.startswith("libsql://"):
            url = "https://" + url[len("libsql://"):]
        self.endpoint = url.rstrip("/") + "/v2/pipeline"
        self.headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }
        self.kind = "Turso (클라우드)"

    def _pipeline(self, statements):
        """statements: [(sql, params), ...] 를 한 번의 요청으로 순서대로 실행"""
        reqs = [{"type": "execute", "stmt": {"sql": "PRAGMA foreign_keys = ON"}}]
        for sql, params in statements:
            reqs.append({
                "type": "execute",
                "stmt": {"sql": sql, "args": [_to_turso_arg(p) for p in (params or [])]},
            })
        reqs.append({"type": "close"})
        resp = requests.post(self.endpoint, json={"requests": reqs},
                             headers=self.headers, timeout=20)
        if resp.status_code != 200:
            raise DBError(f"Turso 요청 실패 (HTTP {resp.status_code}): {resp.text[:200]}")
        results = resp.json()["results"][1:-1]   # PRAGMA, close 제외
        out = []
        for r in results:
            if r["type"] == "error":
                raise DBError(r["error"]["message"])
            res = r["response"]["result"]
            cols = [c["name"] for c in res["cols"]]
            rows = [dict(zip(cols, [_from_turso_value(c) for c in row])) for row in res["rows"]]
            out.append({
                "rows": rows,
                "rowcount": res.get("affected_row_count", 0),
                "lastrowid": int(res["last_insert_rowid"]) if res.get("last_insert_rowid") else None,
            })
        return out

    def query(self, sql, params=None):
        return self._pipeline([(sql, params)])[0]["rows"]

    def execute(self, sql, params=None):
        return self._pipeline([(sql, params)])[0]

    def executescript(self, statements):
        self._pipeline([(s, None) for s in statements])


# ---------------------------------------------------------------
# 로컬 SQLite (테스트용)
# ---------------------------------------------------------------
class LocalDB:
    def __init__(self, path=LOCAL_DB_PATH):
        self.path = str(path)
        self.kind = "로컬 SQLite (테스트)"

    def _conn(self):
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def query(self, sql, params=None):
        with self._conn() as conn:
            return [dict(r) for r in conn.execute(sql, params or [])]

    def execute(self, sql, params=None):
        try:
            with self._conn() as conn:
                cur = conn.execute(sql, params or [])
                return {"rows": [], "rowcount": cur.rowcount, "lastrowid": cur.lastrowid}
        except sqlite3.Error as e:
            raise DBError(str(e)) from e

    def executescript(self, statements):
        with self._conn() as conn:
            for s in statements:
                conn.execute(s)


# ---------------------------------------------------------------
# 공용 함수
# ---------------------------------------------------------------
def get_db():
    url, token = _get_config()
    if url and token:
        return TursoDB(url, token)
    return LocalDB()


def split_sql(text):
    """SQL 파일을 문장 단위로 분리 (-- 주석 제거)"""
    lines = [ln for ln in text.splitlines() if not ln.strip().startswith("--")]
    return [s.strip() for s in "\n".join(lines).split(";") if s.strip()]


def init_database(db, force=False):
    """테이블이 없으면(또는 force=True) schema.sql + seed.sql 실행"""
    exists = db.query(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='movie'")
    if exists and not force:
        return False
    stmts = split_sql((BASE_DIR / "schema.sql").read_text(encoding="utf-8"))
    stmts += split_sql((BASE_DIR / "seed.sql").read_text(encoding="utf-8"))
    stmts = [s for s in stmts if not s.upper().startswith("PRAGMA")]
    db.executescript(stmts)
    return True
