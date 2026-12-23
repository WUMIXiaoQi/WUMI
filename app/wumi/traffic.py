"""WUMI 5.2 特别版 · 流量观测库。

- SQLite 索引 + 正文分块/blobs
- traffic_search（必须指定 host、body_contains ≥3 字符）、traffic_get、traffic_blob
- 录制入口：ToolExecutor.http_request 每次请求都会落库
"""
from __future__ import annotations

import hashlib
import os
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

_ROOT = Path(__file__).resolve().parents[2]
_TRAFFIC_DB = os.environ.get("WUMI_TRAFFIC_DB", str(_ROOT / "data" / "wumi_traffic.db"))
_BLOB_DIR = Path(_TRAFFIC_DB).resolve().parent / "wumi_blobs"
_LOCK = threading.Lock()
_MAX_INLINE = 128 * 1024  # 超过则落 blob 文件


def _connect() -> sqlite3.Connection:
    Path(_TRAFFIC_DB).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(_TRAFFIC_DB, timeout=15)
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
            """CREATE TABLE IF NOT EXISTS exchanges (
                id TEXT PRIMARY KEY, ts REAL, host TEXT, method TEXT, url TEXT,
                path TEXT, status INTEGER, content_type TEXT,
                req_head TEXT, req_body TEXT, resp_head TEXT, resp_body TEXT,
                req_len INTEGER, resp_len INTEGER, req_blob TEXT, resp_blob TEXT,
                task_id TEXT, target_id TEXT, target TEXT
            )"""
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_ex_host ON exchanges(host)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_ex_ts ON exchanges(ts)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_ex_target ON exchanges(task_id, target_id)")


def _store_blob(data: bytes) -> str:
    digest = hashlib.sha256(data).hexdigest()
    _BLOB_DIR.mkdir(parents=True, exist_ok=True)
    f = _BLOB_DIR / digest
    if not f.exists():
        tmp = f.with_suffix(".tmp")
        tmp.write_bytes(data)
        os.replace(tmp, f)
    return digest


def _head(mapping: Any, limit: int = 8000) -> str:
    try:
        items = dict(mapping or {})
    except Exception:
        items = {}
    lines = [f"{k}: {v}" for k, v in items.items()]
    text = "\n".join(lines)
    return text[:limit]


def record_exchange(
    url: str,
    method: str,
    req_headers: Any,
    req_body: Any,
    resp_headers: Any,
    resp_body: Any,
    status: int | None = None,
    task_id: str = "",
    target_id: str = "",
    target: str = "",
) -> str | None:
    """记录一次 HTTP 交换；任何异常都不能影响挖掘主流程。"""
    try:
        parsed = urlparse(url or "")
        host = (parsed.hostname or "").lower()
        if not host:
            return None
        body_in = req_body if isinstance(req_body, (bytes, bytearray)) else (str(req_body or "").encode("utf-8", "replace"))
        body_out = resp_body if isinstance(resp_body, (bytes, bytearray)) else (str(resp_body or "").encode("utf-8", "replace"))
        req_blob = resp_blob = ""
        if len(body_in) > _MAX_INLINE:
            req_blob = _store_blob(bytes(body_in))
            req_text = bytes(body_in[:8192]).decode("utf-8", "replace") + f"\n...[blob {req_blob} len={len(body_in)}]"
        else:
            req_text = bytes(body_in).decode("utf-8", "replace")
        if len(body_out) > _MAX_INLINE:
            resp_blob = _store_blob(bytes(body_out))
            resp_text = bytes(body_out[:8192]).decode("utf-8", "replace") + f"\n...[blob {resp_blob} len={len(body_out)}]"
        else:
            resp_text = bytes(body_out).decode("utf-8", "replace")
        resp_headers = dict(resp_headers or {})
        content_type = ""
        for k, v in resp_headers.items():
            if str(k).lower() == "content-type":
                content_type = str(v)[:120]
                break
        ex_id = uuid.uuid4().hex
        with _LOCK, _connect() as conn:
            conn.execute(
                "INSERT INTO exchanges(id,ts,host,method,url,path,status,content_type,req_head,req_body,"
                "resp_head,resp_body,req_len,resp_len,req_blob,resp_blob,task_id,target_id,target) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    ex_id, time.time(), host, (method or "GET").upper(), url or "",
                    parsed.path or "/", status, content_type,
                    _head(req_headers), req_text, _head(resp_headers), resp_text,
                    len(body_in), len(body_out), req_blob, resp_blob,
                    task_id or "", target_id or "", target or "",
                ),
            )
        return ex_id
    except Exception:
        return None


def search(host: str = "", body_contains: str = "", method: str = "",
           status: int | None = None, limit: int = 5, task_id: str = "") -> list[dict]:
    """搜索流量索引。host 必填。"""
    host = (host or "").strip().lower()
    if not host:
        return []
    try:
        sql = ("SELECT id,ts,host,method,url,path,status,content_type,req_len,resp_len,"
               "substr(req_body,1,240) AS req_preview, substr(resp_body,1,240) AS resp_preview "
               "FROM exchanges WHERE host LIKE ?")
        args: list[Any] = [f"%{host}%"]
        if body_contains:
            if len(body_contains) < 3:
                return []
            like = f"%{body_contains}%"
            sql += " AND (req_body LIKE ? OR resp_body LIKE ?)"
            args += [like, like]
        if method:
            sql += " AND method=?"
            args.append(method.upper())
        if status is not None:
            sql += " AND status=?"
            args.append(int(status))
        if task_id:
            sql += " AND task_id=?"
            args.append(task_id)
        sql += " ORDER BY ts DESC LIMIT ?"
        args.append(max(1, min(int(limit or 5), 50)))
        with _LOCK, _connect() as conn:
            rows = conn.execute(sql, args).fetchall()
        return [dict(r) for r in rows]
    except Exception:
        return []


def get(exchange_id: str) -> dict | None:
    if not exchange_id:
        return None
    try:
        with _LOCK, _connect() as conn:
            row = conn.execute("SELECT * FROM exchanges WHERE id=?", (exchange_id,)).fetchone()
        return dict(row) if row else None
    except Exception:
        return None


def read_blob(hash_value: str, offset: int = 0, length: int = 8192) -> dict:
    hash_value = (hash_value or "").strip()
    if not hash_value or not all(c in "0123456789abcdef" for c in hash_value):
        return {"ok": False, "error": "无效 blob hash"}
    try:
        f = _BLOB_DIR / hash_value
        if not f.exists():
            return {"ok": False, "error": "blob 不存在"}
        data = f.read_bytes()
        offset = max(0, int(offset or 0))
        length = max(1, min(int(length or 8192), 65536))
        chunk = data[offset: offset + length]
        return {
            "ok": True, "hash": hash_value, "total_len": len(data),
            "offset": offset, "length": len(chunk),
            "text": chunk.decode("utf-8", "replace"),
            "has_more": offset + length < len(data),
        }
    except Exception as e:
        return {"ok": False, "error": f"读取 blob 失败: {e}"}

# ---------------- 最近流量 / 统计（供中枢 UI） ----------------

def recent(limit: int = 20, task_id: str = "", target_id: str = "") -> list[dict]:
    try:
        sql = ("SELECT id,ts,host,method,url,path,status,content_type,req_len,resp_len,"
               "task_id,target_id,target,substr(req_body,1,240) AS req_preview,"
               "substr(resp_body,1,240) AS resp_preview FROM exchanges WHERE 1=1")
        args: list[Any] = []
        if task_id:
            sql += " AND task_id=?"
            args.append(task_id)
        if target_id:
            sql += " AND target_id=?"
            args.append(target_id)
        sql += " ORDER BY ts DESC LIMIT ?"
        args.append(max(1, min(int(limit or 20), 200)))
        with _LOCK, _connect() as conn:
            rows = conn.execute(sql, args).fetchall()
        return [dict(r) for r in rows]
    except Exception:
        return []


def stats() -> dict[str, Any]:
    out: dict[str, Any] = {
        "total": 0, "hosts": 0, "tasks": 0, "blob_count": 0, "db": _TRAFFIC_DB,
        "methods": {}, "status_classes": {"2xx": 0, "3xx": 0, "4xx": 0, "5xx": 0, "other": 0},
    }
    try:
        with _LOCK, _connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS total, COUNT(DISTINCT host) AS hosts, "
                "COUNT(DISTINCT task_id) AS tasks FROM exchanges"
            ).fetchone()
            if row:
                out["total"] = int(row["total"] or 0)
                out["hosts"] = int(row["hosts"] or 0)
                out["tasks"] = int(row["tasks"] or 0)
            methods: dict[str, int] = {}
            for r in conn.execute("SELECT method, COUNT(*) AS n FROM exchanges GROUP BY method"):
                methods[str(r["method"] or "GET").upper()] = int(r["n"] or 0)
            out["methods"] = methods
            classes = {"2xx": 0, "3xx": 0, "4xx": 0, "5xx": 0, "other": 0}
            for r in conn.execute("SELECT status, COUNT(*) AS n FROM exchanges GROUP BY status"):
                try:
                    code = int(r["status"]) if r["status"] is not None else 0
                except Exception:
                    code = 0
                key = f"{code // 100}xx" if 200 <= code < 600 and code // 100 in (2, 3, 4, 5) else "other"
                classes[key] += int(r["n"] or 0)
            out["status_classes"] = classes
    except Exception:
        pass
    try:
        if _BLOB_DIR.is_dir():
            out["blob_count"] = sum(1 for _ in _BLOB_DIR.iterdir() if _.is_file())
    except Exception:
        pass
    return out


def timeline(start_ts: float) -> dict[str, int]:
    """按本地日期聚合流量数量，返回 {'YYYY-MM-DD': count}。"""
    out: dict[str, int] = {}
    try:
        with _LOCK, _connect() as conn:
            rows = conn.execute(
                "SELECT strftime('%Y-%m-%d', ts, 'unixepoch', 'localtime') AS d, "
                "COUNT(*) AS n FROM exchanges WHERE ts >= ? GROUP BY d",
                (float(start_ts or 0),),
            ).fetchall()
        for r in rows:
            if r["d"]:
                out[str(r["d"])] = int(r["n"] or 0)
    except Exception:
        pass
    return out
