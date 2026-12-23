"""WUMI 5.2 特别版 · 参数触发矩阵（移植自 AutoHunter 新旧对比 §2.3）。

同一个接口在不同操作下参数并不一样：
  列表首屏  -> pageNum, pageSize
  搜索      -> + keyword, filters
  批量导出  -> + ids[], exportType   （越权高发）
  排序      -> + sortField, order    （SQL 注入高发）
只拿首屏参数会错过真正有攻击面的参数。这里从 JS/HTML 调用点（fetch/axios/$.ajax 等）
静态反推「操作 → 参数集合」，标出每个操作独有参数与高价值参数。

纯本地正则启发式，不发包、不执行 JS；结果只是线索，最终仍需真实请求验证。
"""
from __future__ import annotations

import re
from typing import Any

# 调用点入口：fetch / axios / $.ajax / $.get / $.post / request / http.get ...
_CALL_RE = re.compile(
    r"(?:\bfetch|\baxios(?:\s*\.\s*(?:get|post|put|delete|patch|request))?|"
    r"\$\.(?:ajax|get|post|getJSON)|"
    r"\b(?:request|http|https|api)\s*\.\s*(?:get|post|put|delete|patch|request)|"
    r"\bwx\.request)\s*\(",
    re.I,
)

_URL_LIT_RE = re.compile(r"""['"`]([^'"`\s]{1,300})['"`]""")
_URL_FIELD_RE = re.compile(r"""(?:url|baseURL|endpoint|action)\s*[:=]\s*['"`]([^'"`\s]{1,300})['"`]""", re.I)
_METHOD_INLINE_RE = re.compile(
    r"""(?:method|type)\s*[:=]\s*['"`](GET|POST|PUT|DELETE|PATCH|HEAD|OPTIONS)['"`]""", re.I
)
_AXIOS_METHOD_RE = re.compile(r"axios\s*\.\s*(get|post|put|delete|patch)\b", re.I)

_OBJECT_FIELD_RE = re.compile(
    r"""(?:params|data|body|payload|query|searchInfo|formData|postData)\s*[:=]\s*"""
    r"""(?:JSON\.stringify\s*\(\s*)?\{([^{}]{0,1200})\}""",
    re.S,
)
_JSON_STRINGIFY_RE = re.compile(r"JSON\.stringify\s*\(\s*\{([^{}]{0,1200})\}", re.S)
_QS_STRINGIFY_RE = re.compile(r"(?:qs|\$)\s*\.\s*(?:stringify|param|serialize)\s*\(\s*\{([^{}]{0,800})\}", re.S)

_KEY_RE = re.compile(r"""(?:^|[,{\s])['"]?([A-Za-z_$][\w$.\-]{0,60})['"]?\s*:(?!:)""")
_ARRAY_KEY_RE = re.compile(r"""['"]?([A-Za-z_$][\w$.\-]{0,60})\[\]?['"]?\s*:""")

_STATIC_NOISE = {
    "true", "false", "null", "undefined", "function", "return", "const", "let", "var",
    "if", "else", "this", "window", "document", "success", "error", "complete",
    "contentType", "dataType", "cache", "async", "timeout", "headers", "beforeSend",
}

# 操作类型推断（按优先级）
_OPERATION_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("export", re.compile(r"(?i)export|download|excel|xlsx|(?<![a-z])csv(?![a-z])|(?<![a-z])word(?![a-z])|(?<![a-z])pdf(?![a-z])|导出|下载")),
    ("upload", re.compile(r"(?i)upload|import|multipart|导入|上传")),
    ("sort", re.compile(r"(?i)sort|orderBy|orderby|sortField|排序")),
    ("batch", re.compile(r"(?i)batch|bulk|ids?\b|idList|批量|delete|remove|audit|approve|reject")),
    ("search", re.compile(r"(?i)search|query|list|page|filter|keyword|find|getList|查询|搜索|列表")),
    ("detail", re.compile(r"(?i)detail|getById|getInfo|info|view|show|详情")),
    ("login", re.compile(r"(?i)login|logout|signin|signup|register|auth|captcha|verify")),
]

_HIGH_VALUE_PARAM_RE = re.compile(
    r"(?i)^(?:ids?|idList|ids\[\]|userIds?|uids?|exportType|exportFields?|sortField|sortOrder|order|"
    r"orderBy|orderField|file|files?|fileName|filePath|path|filePath|url|uri|callback|redirect|"
    r"nextUrl|template|tpl|cmd|command|query|sql|searchInfo|token|secret|key|password|apiKey|"
    r"tenantId|orgCode|deptId|roleId|isAdmin|admin|status|type|callbackUrl|targetUrl)$"
)

_MAX_CALLS = 180
_MAX_PARAMS_PER_OP = 40


def _norm_param(name: str) -> str:
    name = (name or "").strip().strip("'\"")
    # ids[] / ids[0] 统一展示成 ids[] 风格
    m = re.match(r"^([A-Za-z_$][\w$]*)\[\d*\]$", name)
    if m:
        return f"{m.group(1)}[]"
    return name


def _extract_keys(blob: str) -> list[str]:
    out: list[str] = []
    for m in _KEY_RE.finditer(blob or ""):
        k = _norm_param(m.group(1))
        if not k or k in _STATIC_NOISE or k.lower() in _STATIC_NOISE:
            continue
        if k not in out:
            out.append(k)
    for m in _ARRAY_KEY_RE.finditer(blob or ""):
        k = _norm_param(m.group(1))
        if k and k not in out and k not in _STATIC_NOISE:
            out.append(k)
    return out


def _infer_operation(url: str, snippet: str) -> str:
    blob = f"{url} {snippet[:500]}"
    for name, pat in _OPERATION_RULES:
        if pat.search(blob):
            return name
    return "request"


def _balanced_snippet(text: str, start: int, limit: int = 900) -> str:
    """从调用 '(' 位置起截取一小段，粗略按括号配平（遇到不配平就截断到 limit）。"""
    depth = 0
    began = False
    end = min(len(text), start + limit)
    for i in range(start, end):
        ch = text[i]
        if ch in "({[":
            depth += 1
            began = True
        elif ch in ")}]":
            depth -= 1
            if began and depth <= 0:
                return text[start:i + 1]
    return text[start:end]


def _parse_callsite(open_idx: int, text: str) -> dict[str, Any] | None:
    paren = text.find("(", open_idx)
    if paren < 0 or paren - open_idx > 60:
        return None
    snippet = _balanced_snippet(text, paren)
    prefix = text[max(0, open_idx - 10):open_idx]

    url = ""
    m = _URL_FIELD_RE.search(snippet)
    if m:
        url = m.group(1)
    else:
        for lm in _URL_LIT_RE.finditer(snippet[:260]):
            cand = lm.group(1)
            if any(tok in cand.lower() for tok in ("/", "http", ".json", ".do", ".action", ".php", ".jsp")) and \
                    not cand.lower().startswith(("application/", "multipart/", "text/", "x-www")):
                url = cand
                break

    method = ""
    mm = _AXIOS_METHOD_RE.search(prefix)
    if mm:
        method = mm.group(1).upper()
    if not method:
        m2 = _METHOD_INLINE_RE.search(snippet)
        method = m2.group(1).upper() if m2 else ("POST" if re.search(r"(?i)json\.stringify|data\s*:", snippet) else "GET")

    keys: list[str] = []
    for pat in (_OBJECT_FIELD_RE, _JSON_STRINGIFY_RE, _QS_STRINGIFY_RE):
        for om in pat.finditer(snippet):
            for k in _extract_keys(om.group(1)):
                if k not in keys:
                    keys.append(k)
    # 兜底：调用点里所有 `key: value` 也收（只对结构化对象片段）
    if not keys and "{" in snippet:
        brace = snippet.find("{")
        end = snippet.find("}", brace)
        if end > brace:
            for k in _extract_keys(snippet[brace + 1:end]):
                if k not in keys:
                    keys.append(k)

    if not url and not keys:
        return None
    operation = _infer_operation(url, snippet)
    return {"url": url[:300], "method": method, "params": keys[:_MAX_PARAMS_PER_OP], "operation": operation}


def extract_param_matrix(text: str) -> dict[str, Any]:
    """从 JS/HTML 文本提取「操作 → 参数」矩阵与独有参数。"""
    text = text or ""
    if len(text) > 600_000:
        text = text[:600_000]

    sites: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    callees = list(_CALL_RE.finditer(text))
    for m in callees[:_MAX_CALLS]:
        parsed = _parse_callsite(m.start(), text)
        if not parsed:
            continue
        sig = (parsed["operation"], parsed["url"], parsed["method"])
        if sig in seen:
            continue
        seen.add(sig)
        sites.append(parsed)

    # 按操作聚合
    by_op: dict[str, dict[str, Any]] = {}
    all_param_ops: dict[str, set[str]] = {}
    param_sites: dict[str, set[str]] = {}
    for site in sites:
        op = site["operation"]
        entry = by_op.setdefault(op, {"operation": op, "urls": [], "methods": [], "params": []})
        if site["url"] and site["url"] not in entry["urls"] and len(entry["urls"]) < 12:
            entry["urls"].append(site["url"])
        if site["method"] and site["method"] not in entry["methods"]:
            entry["methods"].append(site["method"])
        for p in site["params"]:
            if p not in entry["params"]:
                entry["params"].append(p)
            all_param_ops.setdefault(p, set()).add(op)
            if site["url"]:
                param_sites.setdefault(p, set()).add(site["url"])

    operations: list[dict[str, Any]] = []
    all_params: set[str] = set()
    for op, entry in by_op.items():
        all_params.update(entry["params"])
    for op, entry in sorted(by_op.items(), key=lambda kv: -len(kv[1]["params"])):
        other: set[str] = set()
        for op2, e2 in by_op.items():
            if op2 != op:
                other.update(e2["params"])
        unique = [p for p in entry["params"] if p not in other]
        operations.append({
            "operation": op,
            "urls": entry["urls"],
            "methods": entry["methods"],
            "params": entry["params"][:_MAX_PARAMS_PER_OP],
            "unique_params": unique[:_MAX_PARAMS_PER_OP],
        })
        if len(operations) >= 24:
            break

    # 公共参数：出现在 >= 2 个操作里的参数（操作独有参数则不算公共）
    common = sorted(p for p, ops in all_param_ops.items() if len(ops) >= 2 or len(by_op) <= 1)
    high_value = []
    for p in sorted(all_params):
        if _HIGH_VALUE_PARAM_RE.match(p):
            high_value.append({
                "param": p,
                "operations": sorted(all_param_ops.get(p) or []),
                "urls": sorted(param_sites.get(p) or [])[:4],
            })

    return {
        "operations": operations,
        "common_params": common[:60],
        "high_value_params": high_value[:40],
        "sites": len(sites),
        "note": (
            "参数矩阵来自 JS 调用点的静态启发式提取（不是最终结论）；"
            "优先验证各操作独有参数（ids[] / exportType / sortField / path 等），"
            "参数仍不全时用 reverse_from_error 让服务端告诉你缺什么。"
        ),
    }
