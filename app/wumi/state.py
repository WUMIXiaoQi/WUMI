"""WUMI 状态存储：true resume / facts / worker traces / frontier 状态。

独立 SQLite 文件（data/wumi_state.db），不侵入主业务库，
线程安全（worker 运行在 executor 线程）。
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[2]
DB_PATH = os.environ.get("WUMI_STATE_DB", str(_ROOT / "data" / "wumi_state.db"))
_LOCK = threading.Lock()


def _connect() -> sqlite3.Connection:
    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=8000")
    except Exception:
        pass
    return conn


def init() -> None:
    with _LOCK, _connect() as conn:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS worker_turns (
                key TEXT PRIMARY KEY, messages TEXT NOT NULL, rounds INTEGER DEFAULT 0,
                meta TEXT DEFAULT '{}', updated_at REAL
            )"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS worker_facts (
                id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT, target_id TEXT,
                fact TEXT NOT NULL, confidence TEXT DEFAULT 'likely', evidence TEXT DEFAULT '',
                attempts TEXT DEFAULT '', created_at REAL
            )"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS worker_steps (
                id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT, target_id TEXT,
                round INTEGER, tool TEXT, args TEXT, result TEXT, created_at REAL
            )"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS frontier_state (
                target_id TEXT PRIMARY KEY, rounds INTEGER DEFAULT 0,
                last_untested INTEGER DEFAULT -1, updated_at REAL
            )"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS recheck_state (
                target_id TEXT PRIMARY KEY, rounds INTEGER DEFAULT 0,
                reason TEXT DEFAULT '', updated_at REAL
            )"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS worker_steers (
                id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT, target_id TEXT,
                directive TEXT NOT NULL, scope TEXT DEFAULT 'host', created_at REAL
            )"""
        )


def _dump(obj: Any, limit: int = 120_000) -> str:
    """用于 steps/meta 等不要求严格 JSON 的附属字段。"""
    text = json.dumps(obj, ensure_ascii=False, default=str)
    return text if len(text) <= limit else text[:limit] + "...[truncated]"


_RESUME_MAX_CHARS = int(os.environ.get("WUMI_RESUME_MAX_CHARS", "1500000"))


def _messages_size(messages: list[dict]) -> int:
    return len(json.dumps(messages, ensure_ascii=False, default=str))


def _fit_messages(messages: list[dict]) -> list[dict]:
    """把续跑消息历史压缩到体积上限内，且保证 JSON 完整可解析。

    旧实现直接对 JSON 字符串做字符截断，长历史/中文转义后 json.loads 会失败，
    true resume 静默退化成「从零重来」。这里改为结构化压缩：
    1) 非末尾轮次的 tool/assistant 大文本替换成短摘要；
    2) 仍超限就保留 system + 起始 user + 最近 18 条，中间用提示语衔接。
    """
    if not isinstance(messages, list):
        return []
    msgs = [m for m in messages if isinstance(m, dict)]
    if _messages_size(msgs) <= _RESUME_MAX_CHARS:
        return msgs
    cutoff = max(0, len(msgs) - 16)
    slim: list[dict] = []
    for i, m in enumerate(msgs):
        mm = dict(m)
        if i < cutoff:
            if mm.get("role") == "tool":
                content = str(mm.get("content") or "")
                if len(content) > 400:
                    mm["content"] = content[:240] + "...[WUMI resume 压缩]"
            elif mm.get("role") == "assistant":
                content = str(mm.get("content") or "")
                if len(content) > 1000:
                    mm["content"] = content[:500] + "...[WUMI resume 压缩]"
        slim.append(mm)
    if _messages_size(slim) <= _RESUME_MAX_CHARS:
        return slim
    if len(slim) > 24:
        head: list[dict] = []
        for m in slim:
            if m.get("role") in ("system", "user") and len(head) < 3:
                head.append(m)
            else:
                break
        tail = slim[-18:]
        note = {
            "role": "user",
            "content": "[WUMI 续跑] 中间历史因体积上限已压缩；关键事实已写入 facts，可用 traffic_search / search_worker_traces 复查。",
        }
        slim = head + [note] + tail
    return slim


# ---------------- true resume ----------------

def save_turn(key: str, messages: list[dict], rounds: int, meta: dict | None = None) -> None:
    if not key:
        return
    try:
        fitted = _fit_messages(messages)
        messages_json = json.dumps(fitted, ensure_ascii=False, default=str)
        with _LOCK, _connect() as conn:
            conn.execute(
                "INSERT INTO worker_turns(key,messages,rounds,meta,updated_at) VALUES(?,?,?,?,?) "
                "ON CONFLICT(key) DO UPDATE SET messages=excluded.messages, rounds=excluded.rounds, "
                "meta=excluded.meta, updated_at=excluded.updated_at",
                (key, messages_json, int(rounds), _dump(meta or {}, 4000), time.time()),
            )
    except Exception:
        pass


def load_turn(key: str) -> dict | None:
    if not key:
        return None
    try:
        with _LOCK, _connect() as conn:
            row = conn.execute("SELECT * FROM worker_turns WHERE key=?", (key,)).fetchone()
        if not row:
            return None
        return {
            "messages": json.loads(row["messages"]),
            "rounds": int(row["rounds"] or 0),
            "meta": json.loads(row["meta"] or "{}"),
            "updated_at": row["updated_at"],
        }
    except Exception:
        return None


def clear_turn(key: str) -> None:
    if not key:
        return
    try:
        with _LOCK, _connect() as conn:
            conn.execute("DELETE FROM worker_turns WHERE key=?", (key,))
    except Exception:
        pass


# ---------------- facts ----------------

def record_fact(task_id: str, target_id: str, fact: str, confidence: str = "likely",
                evidence: str = "", attempts: str = "") -> dict:
    fact = (fact or "").strip()
    if not fact:
        return {"ok": False, "error": "fact 不能为空"}
    conf = (confidence or "likely").strip().lower()
    if conf not in ("confirmed", "likely", "inferred"):
        conf = "likely"
    try:
        with _LOCK, _connect() as conn:
            conn.execute(
                "INSERT INTO worker_facts(task_id,target_id,fact,confidence,evidence,attempts,created_at) "
                "VALUES(?,?,?,?,?,?,?)",
                (task_id or "", target_id or "", fact[:2000], conf, (evidence or "")[:4000], (attempts or "")[:1000], time.time()),
            )
            rid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        return {"ok": True, "id": rid, "confidence": conf, "message": "事实已记录。"}
    except Exception as e:
        return {"ok": False, "error": f"记录失败: {e}"}


def list_facts(task_id: str = "", target_id: str = "", limit: int = 40,
               query: str = "") -> list[dict]:
    try:
        with _LOCK, _connect() as conn:
            sql = "SELECT * FROM worker_facts WHERE 1=1"
            args: list[Any] = []
            if task_id:
                sql += " AND task_id=?"
                args.append(task_id)
            if target_id:
                sql += " AND target_id=?"
                args.append(target_id)
            if query:
                sql += " AND (fact LIKE ? OR evidence LIKE ? OR attempts LIKE ?)"
                like = f"%{query}%"
                args += [like, like, like]
            sql += " ORDER BY id DESC LIMIT ?"
            args.append(max(1, min(int(limit or 40), 200)))
            rows = conn.execute(sql, args).fetchall()
        return [dict(r) for r in rows]
    except Exception:
        return []


def render_facts_block(task_id: str = "", target_id: str = "", limit: int = 20) -> str:
    rows = list_facts(task_id=task_id, target_id=target_id, limit=limit)
    if not rows:
        return ""
    lines = ["# 已记录事实（带可信度，供你复用；不要重复验证 confirmed 项）"]
    for r in rows[:limit]:
        conf = r.get("confidence") or "likely"
        fact = (r.get("fact") or "").replace("\n", " ")[:300]
        ev = (r.get("evidence") or "").replace("\n", " ")[:160]
        lines.append(f"- [{conf}] {fact}" + (f"（证据：{ev}）" if ev else ""))
    return "\n".join(lines) + "\n\n"


# ---------------- worker traces ----------------

def record_step(task_id: str, target_id: str, rnd: int, tool: str,
                args: dict, result: dict) -> None:
    try:
        with _LOCK, _connect() as conn:
            conn.execute(
                "INSERT INTO worker_steps(task_id,target_id,round,tool,args,result,created_at) "
                "VALUES(?,?,?,?,?,?,?)",
                (task_id or "", target_id or "", int(rnd or 0), tool[:60],
                 _dump(args, 6000), _dump(result, 12000), time.time()),
            )
    except Exception:
        pass


def search_steps(task_id: str = "", query: str = "", limit: int = 10) -> list[dict]:
    try:
        with _LOCK, _connect() as conn:
            sql = "SELECT * FROM worker_steps WHERE 1=1"
            args: list[Any] = []
            if task_id:
                sql += " AND task_id=?"
                args.append(task_id)
            if query:
                sql += " AND (args LIKE ? OR result LIKE ? OR tool LIKE ?)"
                like = f"%{query}%"
                args += [like, like, like]
            sql += " ORDER BY id DESC LIMIT ?"
            args.append(max(1, min(int(limit or 10), 60)))
            rows = conn.execute(sql, args).fetchall()
        return [dict(r) for r in rows]
    except Exception:
        return []


# ---------------- frontier state ----------------

def frontier_get(target_id: str) -> dict:
    try:
        with _LOCK, _connect() as conn:
            row = conn.execute("SELECT * FROM frontier_state WHERE target_id=?", (target_id,)).fetchone()
        if not row:
            return {"rounds": 0, "last_untested": -1}
        return {"rounds": int(row["rounds"] or 0), "last_untested": int(row["last_untested"] if row["last_untested"] is not None else -1)}
    except Exception:
        return {"rounds": 0, "last_untested": -1}


def frontier_set(target_id: str, rounds: int, last_untested: int) -> None:
    if not target_id:
        return
    try:
        with _LOCK, _connect() as conn:
            conn.execute(
                "INSERT INTO frontier_state(target_id,rounds,last_untested,updated_at) VALUES(?,?,?,?) "
                "ON CONFLICT(target_id) DO UPDATE SET rounds=excluded.rounds, "
                "last_untested=excluded.last_untested, updated_at=excluded.updated_at",
                (target_id, int(rounds), int(last_untested), time.time()),
            )
    except Exception:
        pass

# ---------------- 否定复核状态 ----------------

def recheck_get(target_id: str) -> dict:
    try:
        with _LOCK, _connect() as conn:
            row = conn.execute("SELECT * FROM recheck_state WHERE target_id=?", (target_id,)).fetchone()
        if not row:
            return {"rounds": 0, "reason": ""}
        return {"rounds": int(row["rounds"] or 0), "reason": str(row["reason"] or "")}
    except Exception:
        return {"rounds": 0, "reason": ""}


def recheck_mark(target_id: str, reason: str = "") -> None:
    if not target_id:
        return
    try:
        cur = recheck_get(target_id)
        with _LOCK, _connect() as conn:
            conn.execute(
                "INSERT INTO recheck_state(target_id,rounds,reason,updated_at) VALUES(?,?,?,?) "
                "ON CONFLICT(target_id) DO UPDATE SET rounds=excluded.rounds, reason=excluded.reason, "
                "updated_at=excluded.updated_at",
                (target_id, int(cur.get("rounds", 0)) + 1, (reason or "")[:100], time.time()),
            )
    except Exception:
        pass


# ---------------- LLM 自纠偏指令（steer_work） ----------------

def add_steer(task_id: str, target_id: str, directive: str, scope: str = "host") -> dict:
    directive = (directive or "").strip()
    if not directive:
        return {"ok": False, "error": "directive 不能为空"}
    scope = "self" if (scope or "").strip().lower() == "self" else "host"
    try:
        with _LOCK, _connect() as conn:
            conn.execute(
                "INSERT INTO worker_steers(task_id,target_id,directive,scope,created_at) VALUES(?,?,?,?,?)",
                (task_id or "", target_id or "", directive[:1000], scope, time.time()),
            )
            rid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        return {"ok": True, "id": rid, "scope": scope, "message": "纠偏指令已记录，后续轮次自动生效。"}
    except Exception as e:
        return {"ok": False, "error": f"记录失败: {e}"}


def list_steers(task_id: str = "", target_id: str = "", limit: int = 5) -> list[dict]:
    try:
        with _LOCK, _connect() as conn:
            sql = "SELECT * FROM worker_steers WHERE 1=1"
            args: list[Any] = []
            if task_id:
                sql += " AND task_id=?"
                args.append(task_id)
            if target_id:
                sql += " AND target_id=?"
                args.append(target_id)
            sql += " ORDER BY id DESC LIMIT ?"
            args.append(max(1, min(int(limit or 5), 20)))
            rows = conn.execute(sql, args).fetchall()
        return [dict(r) for r in rows]
    except Exception:
        return []


def render_steers_block(task_id: str = "", target_id: str = "", limit: int = 3) -> str:
    rows = list_steers(task_id=task_id, target_id=target_id, limit=limit)
    if not rows:
        return ""
    lines = ["# 纠偏指令（steer_work，按最新在前；优先遵守）"]
    for r in rows[:limit]:
        dt = (r.get("directive") or "").replace("\n", " ")[:300]
        lines.append(f"- [{r.get('scope') or 'host'}] {dt}")
    return "\n".join(lines) + "\n\n"


# ---------------- 单目标步骤查询（否定复核用） ----------------

def recent_steps(task_id: str = "", target_id: str = "", limit: int = 120) -> list[dict]:
    try:
        with _LOCK, _connect() as conn:
            sql = "SELECT * FROM worker_steps WHERE 1=1"
            args: list[Any] = []
            if task_id:
                sql += " AND task_id=?"
                args.append(task_id)
            if target_id:
                sql += " AND target_id=?"
                args.append(target_id)
            sql += " ORDER BY id DESC LIMIT ?"
            args.append(max(1, min(int(limit or 120), 500)))
            rows = conn.execute(sql, args).fetchall()
        return [dict(r) for r in rows]
    except Exception:
        return []


def count_facts(task_id: str = "", target_id: str = "") -> int:
    try:
        with _LOCK, _connect() as conn:
            sql = "SELECT COUNT(*) AS n FROM worker_facts WHERE 1=1"
            args: list[Any] = []
            if task_id:
                sql += " AND task_id=?"
                args.append(task_id)
            if target_id:
                sql += " AND target_id=?"
                args.append(target_id)
            row = conn.execute(sql, args).fetchone()
        return int(row["n"] if row else 0)
    except Exception:
        return 0


# ---------------- 查询 / 统计（供 API / 中枢 UI） ----------------

def list_turns(limit: int = 50) -> list[dict]:
    try:
        with _LOCK, _connect() as conn:
            rows = conn.execute(
                "SELECT key, rounds, meta, updated_at, length(messages) AS messages_bytes "
                "FROM worker_turns ORDER BY updated_at DESC LIMIT ?",
                (max(1, min(int(limit or 50), 200)),),
            ).fetchall()
        out = []
        for r in rows:
            item = dict(r)
            try:
                item["meta"] = json.loads(item.get("meta") or "{}")
            except Exception:
                item["meta"] = {}
            out.append(item)
        return out
    except Exception:
        return []


def list_frontier(limit: int = 100) -> list[dict]:
    try:
        with _LOCK, _connect() as conn:
            rows = conn.execute(
                "SELECT target_id, rounds, last_untested, updated_at FROM frontier_state "
                "ORDER BY updated_at DESC LIMIT ?",
                (max(1, min(int(limit or 100), 500)),),
            ).fetchall()
        return [dict(r) for r in rows]
    except Exception:
        return []


def counts() -> dict[str, int]:
    result = {"facts": 0, "steps": 0, "turns": 0, "frontier": 0}
    try:
        with _LOCK, _connect() as conn:
            for key, table in (("facts", "worker_facts"), ("steps", "worker_steps"),
                               ("turns", "worker_turns"), ("frontier", "frontier_state")):
                try:
                    row = conn.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()
                    result[key] = int(row["n"] if row else 0)
                except Exception:
                    result[key] = 0
    except Exception:
        pass
    return result


def timeline(start_ts: float) -> dict[str, dict[str, int]]:
    """按本地日期聚合事实/轨迹数量：{facts:{date:n}, traces:{date:n}}。"""
    out: dict[str, dict[str, int]] = {"facts": {}, "traces": {}}
    try:
        with _LOCK, _connect() as conn:
            for key, table in (("facts", "worker_facts"), ("traces", "worker_steps")):
                try:
                    rows = conn.execute(
                        f"SELECT strftime('%Y-%m-%d', created_at, 'unixepoch', 'localtime') AS d, "
                        f"COUNT(*) AS n FROM {table} WHERE created_at >= ? GROUP BY d",
                        (float(start_ts or 0),),
                    ).fetchall()
                    for r in rows:
                        if r["d"]:
                            out[key][str(r["d"])] = int(r["n"] or 0)
                except Exception:
                    continue
    except Exception:
        pass
    return out
