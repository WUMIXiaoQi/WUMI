"""真续跑：把 worker 的完整消息历史落库，下一轮原样续在自己对话之后。

对应对比文档：原版续跑=换人接手，只塞一句 hint；WUMI 用 worker_turns 存完整历史。
"""
from __future__ import annotations

import json
from typing import Any

from app.wumi import state as wumi_state


def _valid_tool_history(messages: list[dict]) -> list[dict]:
    """清理孤儿 tool 消息（找不到对应 assistant.tool_calls 的 tool 消息会触发 400）。"""
    if not isinstance(messages, list):
        return []
    out: list[dict] = []
    for i, m in enumerate(messages):
        if not isinstance(m, dict):
            continue
        if m.get("role") == "tool":
            # 向前找最近一条带 tool_calls 的 assistant，确认 id 存在
            tid = m.get("tool_call_id")
            ok = False
            for j in range(i - 1, -1, -1):
                prev = messages[j]
                if not isinstance(prev, dict):
                    continue
                if prev.get("role") == "assistant" and prev.get("tool_calls"):
                    ids = {tc.get("id") for tc in prev.get("tool_calls") if isinstance(tc, dict)}
                    ok = tid in ids
                    break
                if prev.get("role") == "assistant":
                    break
            if not ok:
                continue
        out.append(m)
    return out


def load(key: str) -> dict | None:
    data = wumi_state.load_turn(key)
    if not data:
        return None
    msgs = _valid_tool_history(data.get("messages") or [])
    if not msgs:
        return None
    data["messages"] = msgs
    return data


def save(key: str, messages: list[dict], rounds: int, meta: dict | None = None) -> None:
    if not key:
        return
    # 落库前对旧 tool 响应做体积压缩，避免历史膨胀烧 token。
    try:
        from app.agents.history import summarize_tool_content
        slim: list[dict] = []
        for m in messages:
            if not isinstance(m, dict):
                continue
            if m.get("role") == "tool" and len(str(m.get("content") or "")) > 2000:
                mm = dict(m)
                mm["content"] = summarize_tool_content(str(m.get("content") or ""), m.get("_tool", "tool"))
                slim.append(mm)
            else:
                slim.append(m)
        messages = slim
    except Exception:
        pass
    wumi_state.save_turn(key, messages, rounds, meta or {})


def clear(key: str) -> None:
    wumi_state.clear_turn(key)


def make_key(task_id: str, target_id: str, deepen_count: int = 0) -> str:
    if not task_id or not target_id:
        return ""
    return f"{task_id}:{target_id}:{int(deepen_count or 0)}"
