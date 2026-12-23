"""WUMI 5.2 特别版 · 否定结论复核（移植自 AutoHunter 新旧对比 §2.7）。

worker 说「不可注入 / 无漏洞」时直接信，是漏洞漏掉的主要原因之一。
这里对草率的否定结论做一次自动复核：换手法再打一轮（最多 WUMI_RECHECK_MAX 次/目标）。

触发条件保持保守（只抓明显草率/被挡死的，不对扎实的 no_vuln 空转）：
  1. WAF/403/被拦 命中 >= 2 次，且本轮 http_request 次数偏少（很可能「测一次就放弃」）；
  2. summary/deepen_lead 自曝「只试/仅试/未打穿/被拦/需要登录/无法继续」；
  3. 轮数很少且本轮一条 record_fact 都没有（浅尝辄止）。
"""
from __future__ import annotations

import os
import re

from app.wumi import state as wumi_state

MAX_RECHECK = int(os.environ.get("WUMI_RECHECK_MAX", "1"))

_WAF_RE = re.compile(r"(?i)waf|403|拦截|blocked|forbidden|access denied|rst|reset by peer|10054")
_WEAK_MARKERS = (
    "只试", "仅试", "只测", "仅测", "未深入", "没有深入", "未打穿", "没打穿",
    "无法继续", "未能继续", "需要登录", "需要有效登录", "权限不足", "被拦截",
    "被 waf", "被waf", "waf 拦截", "直接放弃", "未进一步",
)


def _summary_weak(summary: str, deepen_lead: str) -> str:
    text = f"{summary or ''}\n{deepen_lead or ''}".lower()
    for m in _WEAK_MARKERS:
        if m.lower() in text:
            return m
    return ""


def evaluate(task_id: str, target_id: str, result: dict, coverage_records: list[dict] | None = None) -> dict:
    """返回 {go, reason, directive, evidence}。"""
    result = result or {}
    verdict = str(result.get("verdict") or "")
    if verdict != "no_vuln" or result.get("findings"):
        return {"go": False, "reason": "not_no_vuln", "directive": ""}
    st = wumi_state.recheck_get(target_id)
    if int(st.get("rounds", 0)) >= MAX_RECHECK:
        return {"go": False, "reason": "recheck_cap", "directive": ""}

    steps = wumi_state.recent_steps(task_id=task_id, target_id=target_id, limit=160)
    http_count = sum(1 for s in steps if (s.get("tool") or "") == "http_request")
    waf_hits = 0
    for s in steps:
        blob = f"{s.get('args') or ''} {s.get('result') or ''}"
        if _WAF_RE.search(blob):
            waf_hits += 1
    facts_count = wumi_state.count_facts(task_id=task_id, target_id=target_id)
    rounds = int(result.get("rounds") or 0)
    weak = _summary_weak(str(result.get("summary") or ""), str(result.get("deepen_lead") or ""))
    untested = 0
    for rec in coverage_records or []:
        if isinstance(rec, dict):
            try:
                for ep in rec.get("endpoints") or []:
                    if isinstance(ep, dict) and not str(ep.get("result") or ep.get("note") or "").strip():
                        untested += 1
            except Exception:
                continue
            if str(rec.get("remaining") or "").strip():
                untested += 1

    reason = ""
    evidence = ""
    if untested > 0 and http_count < 20:
        reason = "coverage_untested"
        evidence = f"覆盖记录仍有 {untested} 项未测，http_request 仅 {http_count} 次"
    elif waf_hits >= 2 and http_count <= 30:
        reason = "waf_blocked"
        evidence = f"本轮 {waf_hits} 次命中 WAF/403/被拦，http_request 仅 {http_count} 次"
    elif weak and http_count < 20:
        reason = "shallow_negative"
        evidence = f"summary 自曝「{weak}」，http_request 仅 {http_count} 次"
    elif 0 < rounds <= 14 and facts_count == 0 and http_count < 12:
        reason = "low_effort"
        evidence = f"仅 {rounds} 轮 / {http_count} 次 http_request / 0 条 record_fact"

    if not reason:
        return {"go": False, "reason": "solid_negative", "directive": ""}

    parts = [
        "[否定复核] 上一轮判 no_vuln，但系统检测到否定依据不充分：",
        f"{evidence}。不要重复上一轮的请求。",
    ]
    if reason == "waf_blocked":
        parts.append(
            "请换 5 类绕过后复测被拦点：换编码(URL/Unicode/双重)、换 Content-Type(JSON/form/multipart)、"
            "换方法/参数位置(body↔query↔header)、换大小写/双写/注释绕过、换入口(同功能另一接口)。"
        )
    elif reason == "coverage_untested":
        parts.append("请先把覆盖记录里未测的端点/剩余项逐条补测完（最小请求实证），再下结论。")
    elif reason == "shallow_negative":
        parts.append(
            "请换视角重打：未登录/低权限/越权(IDOR)、参数篡改、批量导出、上传/导入、"
            "默认配置与敏感接口；每个可疑点至少实证到「真实影响存在与否」。"
        )
    else:
        parts.append(
            "请对主要攻击面（JS/API/登录/表单/上传/导出/管理端点）做最小实证后再判断；"
            "有实锤立即 submit_finding，仍无洞就把验证过的事实写入 record_fact 并说明原因。"
        )
    directive = " ".join(parts)[:900]
    return {"go": True, "reason": reason, "directive": directive, "evidence": evidence}


def mark(target_id: str, reason: str = "") -> None:
    wumi_state.recheck_mark(target_id, reason)
