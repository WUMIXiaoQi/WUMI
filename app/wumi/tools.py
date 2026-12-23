"""WUMI 新增工具 schema + 工具派发。

这些工具在 worker 的 function calling 循环里可用：
  - 技能：load_skill / search_skills
  - 侦察：api_recon / classify_site / crawl_mpa / extract_params /
          reverse_from_error / detect_auth_gates / build_perm_tree
  - 流量：traffic_search / traffic_get / traffic_blob
  - 事实：record_fact / search_worker_traces
"""
from __future__ import annotations

from typing import Any


WUMI_TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "load_skill",
            "description": "加载安全专项技能全文（SQLi/XSS/SSRF/IDOR/文件上传/JWT/竞态/请求走私等 48 个，含 wumi-playbook 作战总纲）。先 search_skills 找名字，或直接按漏洞类型/口径传 name。技能是打法参考，验证仍要回到真实请求。",
            "parameters": {
                "type": "object",
                "properties": {"name": {"type": "string", "description": "技能名，如 sqli、xss、idor、file-upload"}},
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_skills",
            "description": "按关键词搜索安全技能库（中文/英文均可）。",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string", "description": "关键词，如 SQL 注入、上传、越权"}},
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "api_recon",
            "description": "五阶段一站式接口侦察：判断 SPA/MPA → 抓页面/JS/爬 MPA → 提取接口与参数 → 鉴权门 → 权限树。不知道目标有哪些接口时第一件事调它，别凭猜测打 /admin /api/user。返回精简接口清单，作为后续实证起点。",
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {"type": "string", "description": "目标入口 URL；留空用当前目标"},
                    "cookie": {"type": "string", "description": "可选 Cookie（系统会话已带则不用传）"},
                    "max_pages": {"type": "integer", "description": "MPA 爬取页数上限，默认 40，最大 200"},
                    "max_routes": {"type": "integer", "description": "返回接口数上限，默认 20"},
                    "use_runtime": {"type": "boolean", "description": "是否同时跑浏览器运行时收割（默认 false；环境不支持时自动跳过）", "default": False},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "classify_site",
            "description": "判断站点是 SPA / MPA / hybrid / unknown（打分制）。不确定走 JS 路线还是表单爬虫路线时调用。",
            "parameters": {
                "type": "object",
                "properties": {"url": {"type": "string", "description": "目标 URL；留空用当前目标"}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "crawl_mpa",
            "description": "MPA 传统后台爬虫：抓同站页面、表单、输入参数、链接。适用于 JSP/ASP/PHP/.do/.action 站点。",
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {"type": "string", "description": "入口 URL；留空用当前目标"},
                    "max_pages": {"type": "integer", "description": "页数上限，默认 40"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "extract_params",
            "description": "从 JS/HTML 文本里反推候选参数名（静态线索，不是最终结论）。",
            "parameters": {
                "type": "object",
                "properties": {"text": {"type": "string", "description": "JS 或 HTML 文本"}},
                "required": ["text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "reverse_from_error",
            "description": "发一个残缺请求，从服务端报错里反推缺少的参数名。比盲猜参数快；候选参数仍需补发验证。",
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {"type": "string", "description": "接口 URL；留空用当前目标"},
                    "method": {"type": "string", "default": "POST"},
                    "data": {"type": "string", "description": "表单/原始请求体，可空"},
                    "json_body": {"type": "object", "description": "JSON 请求体，可空"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "detect_auth_gates",
            "description": "识别鉴权三道门：渲染门（localStorage/sessionStorage key）、拦截器门（401/errno）、内容门（菜单/权限接口）。",
            "parameters": {
                "type": "object",
                "properties": {"url": {"type": "string", "description": "目标 URL；留空用当前目标"}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "build_perm_tree",
            "description": "从 JS 文本尽力还原权限码→路由映射（静态近似，用于菜单空时定位内容门）。",
            "parameters": {
                "type": "object",
                "properties": {"text": {"type": "string", "description": "JS 文本，可从页面源码或 JS bundle 复制"}},
                "required": ["text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "traffic_search",
            "description": "搜索 WUMI 流量录制库（发过的 HTTP 请求/响应）。必须指定 host；body_contains ≥3 字符时全文搜索。默认只回少量轻量索引。",
            "parameters": {
                "type": "object",
                "properties": {
                    "host": {"type": "string", "description": "目标域名或 host（必填），如 example.com 或子串"},
                    "body_contains": {"type": "string", "description": "响应/请求体包含的文本（≥3 字符）"},
                    "method": {"type": "string", "description": "HTTP 方法过滤，如 POST"},
                    "status": {"type": "integer", "description": "状态码过滤"},
                    "limit": {"type": "integer", "description": "返回条数，默认 5"},
                },
                "required": ["host"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "traffic_get",
            "description": "按 ID 查看一条完整流量（请求/响应头 + 正文）。",
            "parameters": {
                "type": "object",
                "properties": {"id": {"type": "string", "description": "traffic_search 返回的 id"}},
                "required": ["id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "traffic_blob",
            "description": "分段读取超大流量正文（按 sha256 hash + offset/length）。",
            "parameters": {
                "type": "object",
                "properties": {
                    "hash": {"type": "string", "description": "blob sha256 哈希"},
                    "offset": {"type": "integer", "default": 0},
                    "length": {"type": "integer", "default": 8192},
                },
                "required": ["hash"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "record_fact",
            "description": "记录一条带可信度的事实（confirmed/likely/inferred + 证据 + 尝试次数）。边发现边写回，轮次预算可能随时耗尽。",
            "parameters": {
                "type": "object",
                "properties": {
                    "fact": {"type": "string", "description": "事实内容，如：/api/user/list 未授权可读用户数据"},
                    "confidence": {"type": "string", "enum": ["confirmed", "likely", "inferred"], "description": "可信度"},
                    "evidence": {"type": "string", "description": "证据摘要（请求/响应/命中的内容）"},
                    "attempts": {"type": "string", "description": "已尝试的验证方式和次数"},
                },
                "required": ["fact"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_worker_traces",
            "description": "跨 worker 搜索执行痕迹（工具调用/结果/报错/参数）。不必先知道是哪条路线，适合复用前序 worker 的过程级观察。",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "搜索关键词（参数名/路径/报错/响应片段等）"},
                    "limit": {"type": "integer", "default": 10},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "acceptance_check",
            "description": "提交前本地验收器：按当前 SRC 模式检查 Finding 是否达到收录口径（EduSRC 四类敏感信息死规矩/未授权三选一/反射XSS/XSS固定文本；企业SRC 生产红线/业务影响/半成品/写操作回读）。返回 blockers/warnings/next_steps。submit_finding 前先调用它，有 blockers 就补齐或 finish.deepen_lead。",
            "parameters": {
                "type": "object",
                "properties": {
                    "finding": {"type": "object", "description": "待检查的 Finding 对象（字段与 submit_finding 相同）"}
                },
                "required": ["finding"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "runtime_harvest",
            "description": "浏览器运行时收割：起无头浏览器打开目标，抓 XHR/fetch 接口与参数、WebSocket 帧、localStorage 鉴权键、可选加密参数明文 Hook / 反调试 / React 路由，并轻量点击菜单/链接做路由覆盖。适用于 SPA、需要登录或点击才发接口的站点；抓到的流量自动进 WUMI 流量库。环境没装浏览器时会返回 available=false，不影响其它工具。",
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {"type": "string", "description": "入口 URL；留空用当前目标"},
                    "cookie": {"type": "string", "description": "可选 Cookie（系统会话已带则不用传）"},
                    "max_pages": {"type": "integer", "description": "最多访问页面数，默认 10"},
                    "max_routes": {"type": "integer", "description": "最多遍历路由数，默认 20"},
                    "max_runtime_sec": {"type": "number", "description": "总时长上限（秒），默认 150"},
                    "enable_crypto_hook": {"type": "boolean", "description": "拦截加密前明文（JSON.stringify/CryptoJS/JSEncrypt/sm2/sm4 等），默认 false", "default": False},
                    "enable_anti_debug": {"type": "boolean", "description": "反调试 bypass，默认 false", "default": False},
                    "enable_react_routes": {"type": "boolean", "description": "从 React Fiber 补全路由，默认 false", "default": False},
                    "record_ws": {"type": "boolean", "description": "录制 WebSocket 帧，默认 true", "default": True},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "param_matrix",
            "description": "参数触发矩阵：从 JS/HTML 调用点反推「操作类型 → 参数集合」，标出每个操作独有参数（ids[] / exportType / sortField / path 等真攻击面）和高价值参数。参数不够时先用它，再用 reverse_from_error 实测。",
            "parameters": {
                "type": "object",
                "properties": {"text": {"type": "string", "description": "JS 或 HTML 文本（可从页面源码/JS bundle 复制）"}},
                "required": ["text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "steer_work",
            "description": "给自己/后续 worker 下达纠偏指令（自我纠偏或交接注意事项）。指令会写入状态库，从下一轮起自动注入上下文。",
            "parameters": {
                "type": "object",
                "properties": {
                    "directive": {"type": "string", "description": "纠偏指令，如：别再猜路径了，先用 runtime_harvest 拿接口清单"},
                    "scope": {"type": "string", "enum": ["self", "host"], "description": "self=本轮后续轮次；host=后续接手该目标的 worker（默认）", "default": "host"},
                },
                "required": ["directive"],
            },
        },
    },
]


def _worker_ids(worker) -> tuple[str, str]:
    meta = getattr(worker, "target_meta", {}) or {}
    task_id = str(meta.get("wumi_task_id") or getattr(worker, "_wumi_task_id", "") or "")
    target_id = str(meta.get("wumi_target_id") or getattr(worker, "_wumi_target_id", "") or "")
    return task_id, target_id


def _recorder(worker):
    """返回给 recon / 自抓取使用的流量录制回调，异常绝不打断主流程。"""
    task_id, target_id = _worker_ids(worker)

    def _record(url="", method="GET", req_headers=None, req_body="", resp_headers=None,
                resp_body="", status=None, **_kw):
        try:
            from app.wumi import traffic
            traffic.record_exchange(
                url=str(url or getattr(worker, "target", "") or ""),
                method=str(method or "GET"),
                req_headers=req_headers or {},
                req_body=req_body or "",
                resp_headers=resp_headers or {},
                resp_body=resp_body or "",
                status=status,
                task_id=task_id,
                target_id=target_id,
                target=str(getattr(worker, "target", "") or ""),
            )
        except Exception:
            pass

    return _record


def _parse_cookie(cookie: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for part in (cookie or "").replace("\n", ";").split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            if k.strip():
                out[k.strip()] = v.strip()
    return out


def _headers(worker, cookie: str = "") -> dict[str, str]:
    h: dict[str, str] = {}
    ex = getattr(worker, "executor", None)
    if ex is not None:
        for k, v in (getattr(ex, "_session_headers", {}) or {}).items():
            h[str(k)] = str(v)
        cookies = getattr(ex, "_session_cookies", {}) or {}
        if cookies:
            h["Cookie"] = "; ".join(f"{k}={v}" for k, v in cookies.items())
    if cookie:
        h["Cookie"] = cookie
    return h


def _http_get(worker, url: str, cookie: str = "", timeout: float = 15.0,
              follow: bool = True) -> dict:
    """带会话、代理、流量录制的 GET。返回 {url, html, headers, status, error}。"""
    from app.wumi import opsec
    if not str(url).startswith(("http://", "https://")):
        url = "http://" + str(url)
    headers = _headers(worker, cookie)
    headers.setdefault("User-Agent", "Mozilla/5.0 (WUMI)")
    try:
        with opsec.make_httpx_client(url, verify=False, follow_redirects=follow,
                                     timeout=timeout, headers=headers) as cli:
            with cli.stream("GET", url) as resp:
                chunks: list[bytes] = []
                total = 0
                limit = 2 * 1024 * 1024
                for chunk in resp.iter_bytes():
                    if not chunk:
                        continue
                    room = limit - total
                    if room <= 0:
                        break
                    chunks.append(chunk[:room])
                    total += min(len(chunk), room)
                    if total >= limit:
                        break
                raw = b"".join(chunks)
                encoding = resp.encoding or "utf-8"
                html = raw.decode(encoding, "replace")
                final_url = str(resp.url)
                status = resp.status_code
                resp_headers = dict(resp.headers)
        _recorder(worker)(
            url=final_url, method="GET",
            req_headers=dict(headers), req_body="",
            resp_headers=resp_headers, resp_body=raw[:2_000_000], status=status,
        )
        return {"url": final_url, "html": html, "headers": resp_headers,
                "status": status, "error": ""}
    except Exception as exc:  # noqa: BLE001
        return {"url": url, "html": "", "headers": {}, "status": 0,
                "error": f"{type(exc).__name__}: {exc}"}


def _fetch_self(worker, cookie: str = "", url: str = "") -> tuple[str, str, str]:
    """向后兼容的 (url, html, inline_js) 封装。"""
    target = url or getattr(worker, "target", "") or ""
    got = _http_get(worker, target, cookie=cookie)
    inline = ""
    try:
        from app.wumi.recon import parse_page
        inline = parse_page(got.get("html") or "").get("inline_js") or ""
    except Exception:
        pass
    return got.get("url") or target, got.get("html") or "", inline


def _fetch_page_and_js(worker, url: str, cookie: str = "", max_js: int = 6) -> tuple[dict, str]:
    """抓页面 + 同域外链 JS（最多 max_js 个），返回 (page_info, combined_js)。"""
    from urllib.parse import urljoin, urlparse
    from app.wumi import recon
    got = _http_get(worker, url, cookie=cookie)
    html = got.get("html") or ""
    if not html:
        return got, ""
    page = recon.parse_page(html)
    base_host = (urlparse(got.get("url") or url).hostname or "").lower()
    js_parts = [page.get("inline_js") or ""]
    for src in (page.get("scripts") or [])[:max_js]:
        full = urljoin(got.get("url") or url, src)
        if base_host and (urlparse(full).hostname or "").lower() != base_host:
            continue
        js_got = _http_get(worker, full, cookie=cookie, timeout=10.0)
        if js_got.get("html"):
            js_parts.append(js_got["html"])
        if sum(len(x) for x in js_parts) > 500_000:
            break
    return got, "\n".join(js_parts)[:500_000]


def dispatch(worker, name: str, args: dict, rnd: int) -> dict | None:
    """处理 WUMI 工具；不是 WUMI 工具返回 None。"""
    if name in ("load_skill", "search_skills", "api_recon", "classify_site", "crawl_mpa",
                "extract_params", "reverse_from_error", "detect_auth_gates", "build_perm_tree",
                "traffic_search", "traffic_get", "traffic_blob", "record_fact",
                "search_worker_traces", "acceptance_check",
                "runtime_harvest", "param_matrix", "steer_work"):
        args = args if isinstance(args, dict) else {}
        worker._mark_tool_used(name, rnd)
        try:
            return _run(worker, name, args)
        except Exception as e:
            return {"ok": False, "error": f"{name} 执行异常: {type(e).__name__}: {e}"}
    return None


def _run(worker, name: str, args: dict) -> dict:
    task_id, target_id = _worker_ids(worker)

    if name == "load_skill":
        from app.wumi import skills
        skill_name = str(args.get("name") or "").strip()
        content = skills.load_skill(skill_name)
        if not content:
            return {"ok": False, "error": f"技能不存在: {skill_name}",
                    "available": skills.skill_names()[:60]}
        return {"ok": True, "name": skill_name, "content": content}

    if name == "search_skills":
        from app.wumi import skills
        hits = skills.search_skills(str(args.get("query") or ""))
        return {"ok": True, "hits": [{"name": h["name"], "description": h["description"]} for h in hits]}

    if name == "api_recon":
        from app.wumi import recon
        url = str(args.get("url") or "").strip() or getattr(worker, "target", "")
        return recon.api_recon(
            url, headers=_headers(worker, str(args.get("cookie") or "")),
            max_pages=int(args.get("max_pages") or 40),
            max_routes=int(args.get("max_routes") or 20),
            record=_recorder(worker),
            use_runtime=bool(args.get("use_runtime", False)),
        )

    if name == "classify_site":
        from app.wumi import recon
        url = str(args.get("url") or "").strip() or getattr(worker, "target", "")
        got = _http_get(worker, url, cookie=str(args.get("cookie") or ""))
        if not got.get("html"):
            return {"ok": False, "url": url, "error": got.get("error") or "页面抓取为空",
                    "guidance": "确认 URL 可达；也可直接用 http_request 取证。"}
        result = recon.classify_site(got["html"], got["url"] or url)
        result["status"] = got.get("status")
        return result

    if name == "crawl_mpa":
        from app.wumi import recon
        url = str(args.get("url") or "").strip() or getattr(worker, "target", "")
        return recon.crawl_mpa(url, headers=_headers(worker),
                               max_pages=int(args.get("max_pages") or 40),
                               record=_recorder(worker))

    if name == "extract_params":
        from app.wumi import recon
        return recon.extract_params(str(args.get("text") or ""))

    if name == "reverse_from_error":
        from app.wumi import recon
        url = str(args.get("url") or "").strip() or getattr(worker, "target", "")
        return recon.reverse_from_error(
            url, method=str(args.get("method") or "POST"),
            data=args.get("data"), json_body=args.get("json_body"),
            headers=_headers(worker), record=_recorder(worker),
        )

    if name == "detect_auth_gates":
        from app.wumi import recon
        url = str(args.get("url") or "").strip() or getattr(worker, "target", "")
        got, js_text = _fetch_page_and_js(worker, url, cookie=str(args.get("cookie") or ""))
        if not got.get("html"):
            return {"ok": False, "url": url, "error": got.get("error") or "页面抓取为空",
                    "guidance": "确认 URL 可达后再调用，或先 http_request 取证。"}
        result = recon.detect_auth_gates(got["html"], js_text)
        result["url"] = got.get("url") or url
        result["status"] = got.get("status")
        result["js_chars"] = len(js_text)
        return result

    if name == "build_perm_tree":
        from app.wumi import recon
        return recon.build_perm_tree(str(args.get("text") or ""))

    if name == "traffic_search":
        from app.wumi import traffic
        host = str(args.get("host") or "").strip()
        if not host:
            return {"ok": False, "error": "traffic_search 必须指定 host", "guidance": "传目标域名或子串，如 example.com"}
        rows = traffic.search(
            host=host, body_contains=str(args.get("body_contains") or ""),
            method=str(args.get("method") or ""), status=args.get("status"),
            limit=int(args.get("limit") or 5), task_id=task_id,
        )
        return {"ok": True, "count": len(rows), "exchanges": rows}

    if name == "traffic_get":
        from app.wumi import traffic
        row = traffic.get(str(args.get("id") or ""))
        if not row:
            return {"ok": False, "error": "未找到该流量 id"}
        return {"ok": True, "exchange": row}

    if name == "traffic_blob":
        from app.wumi import traffic
        return traffic.read_blob(str(args.get("hash") or ""), int(args.get("offset") or 0),
                                 int(args.get("length") or 8192))

    if name == "record_fact":
        from app.wumi import state
        return state.record_fact(
            task_id, target_id, str(args.get("fact") or ""),
            str(args.get("confidence") or "likely"),
            str(args.get("evidence") or ""), str(args.get("attempts") or ""),
        )

    if name == "search_worker_traces":
        from app.wumi import state
        rows = state.search_steps(task_id=task_id, query=str(args.get("query") or ""),
                                  limit=int(args.get("limit") or 10))
        return {"ok": True, "count": len(rows), "traces": rows}

    if name == "acceptance_check":
        from app.wumi import doctrine
        finding = args.get("finding")
        if not isinstance(finding, dict) or not finding:
            return {"ok": False, "error": "finding 必须是非空对象（字段与 submit_finding 相同）",
                    "guidance": "把准备提交的 Finding 原样传给 acceptance_check；有 blockers 就先补齐证据。"}
        src_type = getattr(worker, "src_type", "edusrc")
        result = doctrine.acceptance_check(finding, src_type=src_type)
        result["guidance"] = (
            "自检通过：可以 submit_finding（仍需 check_duplicate_finding）。"
            if result.get("ok") else
            "自检未通过：先按 blockers/next_steps 补齐实证；打不穿就 finish(deepen_lead=...)。"
        )
        return result

    if name == "runtime_harvest":
        from app.wumi import runtime
        url = str(args.get("url") or "").strip() or getattr(worker, "target", "")
        cookie_arg = str(args.get("cookie") or "").strip()
        try:
            cookies = worker.executor._session_cookies if worker.executor else {}
            if not cookie_arg and isinstance(cookies, dict) and cookies:
                cookie_arg = "; ".join(f"{k}={v}" for k, v in cookies.items())
        except Exception:
            pass
        return runtime.harvest(
            url, cookie=cookie_arg, headers=_headers(worker, cookie_arg),
            max_pages=int(args.get("max_pages") or 10),
            max_routes=int(args.get("max_routes") or 20),
            max_runtime_sec=float(args.get("max_runtime_sec") or 150.0),
            enable_crypto_hook=bool(args.get("enable_crypto_hook", False)),
            enable_anti_debug=bool(args.get("enable_anti_debug", False)),
            enable_react_routes=bool(args.get("enable_react_routes", False)),
            record_ws=bool(args.get("record_ws", True)),
            record=_recorder(worker),
        )

    if name == "param_matrix":
        from app.wumi.param_matrix import extract_param_matrix
        return extract_param_matrix(str(args.get("text") or ""))

    if name == "steer_work":
        from app.wumi import state
        return state.add_steer(
            task_id, target_id, str(args.get("directive") or ""),
            str(args.get("scope") or "host"),
        )

    return None
