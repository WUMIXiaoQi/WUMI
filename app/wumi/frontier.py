"""前沿驱动深挖（移植对比文档设计目标）。

规则（对齐文档 §2.6）：
  0 僵尸检测：未测数没减少（prev >= cur > 0）→ 不继续
  1 没前沿 → 不继续
  2 前沿轮次用完（>= MAX_FRONTIER_ROUNDS）→ 不继续
  3 有前沿 + 轮次还有 → 继续
"""
from __future__ import annotations

import os
import re

from app.wumi import state as wumi_state

MAX_FRONTIER_ROUNDS = int(os.environ.get("WUMI_MAX_FRONTIER_ROUNDS", "6"))

_UNTESTED_RE = re.compile(
    r"未测|待测|未验证|未覆盖|未跑|pending|todo|untested|not\s*tested|unverified", re.I
)


def _endpoint_untested(ep: dict) -> bool:
    if not isinstance(ep, dict):
        return False
    result = str(ep.get("result") or ep.get("note") or "").strip()
    if not result:
        return True
    return bool(_UNTESTED_RE.search(result))


def count_frontier(coverage_records: list[dict] | None) -> tuple[int, list[str]]:
    """从 coverage 记录里统计未测端点数，返回 (数量, 摘要)。"""
    untested = 0
    samples: list[str] = []
    for rec in coverage_records or []:
        if not isinstance(rec, dict):
            continue
        for ep in rec.get("endpoints") or []:
            if _endpoint_untested(ep):
                untested += 1
                method = str(ep.get("method") or "GET").upper()
                path = str(ep.get("path") or ep.get("url") or "")[:160]
                if path:
                    samples.append(f"{method} {path}")
        remaining = str(rec.get("remaining") or "").strip()
        if remaining:
            # 有剩余说明还有前沿，至少算 1 个
            untested += 1
            samples.append(f"remaining: {remaining[:160]}")
    return untested, samples[:8]


def evaluate(*, task_id: str, target_id: str, tgt, coverage_records: list[dict] | None) -> dict:
    """返回 {go: bool, directive: str, untested: int, reason: str}。"""
    untested, samples = count_frontier(coverage_records)
    st = wumi_state.frontier_get(target_id)
    prev = int(st.get("last_untested", -1))
    rounds = int(st.get("rounds", 0))
    if untested <= 0:
        return {"go": False, "untested": 0, "reason": "no_frontier", "directive": ""}
    if prev >= 0 and untested >= prev and prev > 0:
        return {"go": False, "untested": untested, "reason": "zombie_no_progress", "directive": ""}
    if rounds >= MAX_FRONTIER_ROUNDS:
        return {"go": False, "untested": untested, "reason": "rounds_exhausted", "directive": ""}
    tail = "；".join(samples) if samples else ""
    directive = (
        f"[前沿续测] 覆盖记录显示还有 {untested} 个未测端点/剩余项。"
        f"优先补测：{tail[:600]}。"
        f"全部补测并确认无洞后再 finish(no_vuln)，有实锤立即 submit_finding。"
    )
    return {"go": True, "untested": untested, "reason": "frontier", "directive": directive}


def mark_round(target_id: str, untested: int) -> None:
    st = wumi_state.frontier_get(target_id)
    wumi_state.frontier_set(target_id, int(st.get("rounds", 0)) + 1, int(untested))
