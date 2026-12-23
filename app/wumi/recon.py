"""WUMI 5.2 特别版 · 接口侦察能力。

纯 Python/httpx，不依赖 Playwright 也能工作；运行时收割等浏览器能力后续可按需接入。
"""
from __future__ import annotations

import json
import re
import time
from html import unescape
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx


def _client(headers: dict[str, str] | None = None, follow: bool = True,
            timeout: float = 15.0, url: str = "") -> httpx.Client:
    from app.wumi import opsec
    return opsec.make_httpx_client(
        url,
        verify=False,
        follow_redirects=follow,
        timeout=timeout,
        headers=headers or {},
    )


def _maybe_record(record, response, fallback_url: str = "") -> None:
    """把一次 httpx 响应交给流量录制回调；任何异常都不影响侦察主流程。"""
    if not record:
        return
    try:
        req = getattr(response, "request", None)
        try:
            body_text = response.text
        except Exception:
            body_text = ""
        req_content = getattr(req, "content", b"") if req is not None else b""
        record(
            url=str(getattr(response, "url", fallback_url) or fallback_url),
            method=str(getattr(req, "method", "GET") or "GET"),
            req_headers=dict(getattr(req, "headers", {}) or {}),
            req_body=req_content[:200_000] if isinstance(req_content, (bytes, bytearray)) else str(req_content)[:200_000],
            resp_headers=dict(getattr(response, "headers", {}) or {}),
            resp_body=(body_text or "")[:2_000_000],
            status=getattr(response, "status_code", None),
        )
    except Exception:
        pass


def _visible_text(html: str) -> str:
    text = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", html or "")
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    text = unescape(text)
    return re.sub(r"\s+", " ", text).strip()


_STATIC_ASSET_EXT_RE = re.compile(
    r"\.(?:js|mjs|css|map|png|jpe?g|gif|svg|ico|webp|woff2?|ttf|eot|otf|mp3|mp4|webm|pdf|zip|rar|7z)$",
    re.I,
)


def _is_static_asset_url(url: str) -> bool:
    """静态资源（JS/CSS/图片/字体/压缩包）不是 API/上传接口，别当接口塞给 worker。"""
    try:
        path = (urlparse(str(url or "")).path or "").rstrip("/")
        return bool(_STATIC_ASSET_EXT_RE.search(path))
    except Exception:
        return False


class _PageParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.scripts: list[str] = []
        self.links: list[str] = []
        self.forms: list[dict] = []
        self.assets: list[str] = []
        self._cur_script: list[str] | None = None
        self._cur_form: dict | None = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        t = tag.lower()
        if t == "script":
            if a.get("src"):
                self.scripts.append(a["src"])
            self._cur_script = []
        elif t == "link" and a.get("href"):
            self.assets.append(a["href"])
        elif t == "a" and a.get("href"):
            self.links.append(a["href"])
        elif t == "form":
            self._cur_form = {
                "action": a.get("action") or "",
                "method": (a.get("method") or "GET").upper(),
                "params": [],
            }
            self.forms.append(self._cur_form)
        elif t in ("input", "select", "textarea") and self._cur_form is not None:
            name = a.get("name")
            if name and name not in self._cur_form["params"]:
                self._cur_form["params"].append(name)

    def handle_endtag(self, tag):
        if tag.lower() == "script":
            self._cur_script = None
        elif tag.lower() == "form":
            self._cur_form = None

    def handle_data(self, data):
        if self._cur_script is not None:
            self._cur_script.append(data)

    def inline_scripts(self) -> str:
        # 上面没收集 inline；用正则兜底
        return ""


def parse_page(html: str) -> dict:
    p = _PageParser()
    try:
        p.feed(html or "")
    except Exception:
        pass
    inline = "\n".join(re.findall(r"(?is)<script[^>]*>(.*?)</script>", html or ""))
    return {
        "scripts": list(dict.fromkeys(p.scripts)),
        "assets": list(dict.fromkeys(p.assets)),
        "links": list(dict.fromkeys(p.links)),
        "forms": p.forms,
        "inline_js": inline,
    }


def classify_site(html: str, url: str = "") -> dict:
    """按对比文档的设计目标做 SPA/MPA 打分分流。"""
    low = (html or "").lower()
    visible = _visible_text(html or "")
    script_count = len(re.findall(r"(?i)<script\b", html or ""))
    js_bytes = sum(len(x or "") for x in re.findall(r"(?is)<script[^>]*>.*?</script>", html or ""))
    spa = 0
    mpa = 0
    spa_reasons: list[str] = []
    mpa_reasons: list[str] = []
    if re.search(r"(?i)(id|class)=[\"']?(app|root|__next|__nuxt)[\"']?", html or ""):
        spa += 30
        spa_reasons.append("mount point")
    if len(visible) < 200 and script_count >= 2:
        spa += 25
        spa_reasons.append("empty shell")
    if script_count >= 3:
        spa += 15
        spa_reasons.append(f"scripts={script_count}")
    if js_bytes > 200_000:
        spa += 15
        spa_reasons.append(f"js_bytes={js_bytes}")
    if re.search(r"webpack|vite|vue|react|angular|__webpack", low):
        spa += 10
        spa_reasons.append("framework")
    form_count = len(re.findall(r"(?i)<form\b", html or ""))
    mpa += min(40, form_count * 15)
    if form_count:
        mpa_reasons.append(f"forms={form_count}")
    if re.search(r"\.(?:do|action|jsp|aspx|php)\b", low):
        mpa += 12
        mpa_reasons.append("legacy extension")
    if re.search(r"jsessionid|struts|shiro", low):
        mpa += 10
        mpa_reasons.append("legacy session/cookie")
    if len(visible) > 1500:
        mpa += 20
        mpa_reasons.append(f"visible_chars={len(visible)}")
    elif len(visible) > 800:
        mpa += 12
        mpa_reasons.append(f"visible_chars={len(visible)}")
    if len(page_links := re.findall(r"(?i)<a\b[^>]*href=", html or "")) >= 20 and form_count >= 1:
        mpa += 10
        mpa_reasons.append(f"content_links={len(page_links)}")

    if spa >= 55 and mpa >= 35:
        site_type = "hybrid"
    elif spa >= 55:
        site_type = "spa"
    elif mpa >= 35:
        site_type = "mpa"
    else:
        site_type = "unknown"
    return {
        "url": url,
        "site_type": site_type,
        "scores": {"spa": spa, "mpa": mpa},
        "signals": {"spa": spa_reasons, "mpa": mpa_reasons},
        "visible_chars": len(visible),
        "script_count": script_count,
    }


def crawl_mpa(url: str, headers: dict[str, str] | None = None, max_pages: int = 40,
              record=None) -> dict:
    """MPA 传统后台爬虫：收集页面、表单、参数、同站链接。"""
    if not re.match(r"^https?://", url or "", re.I):
        url = "http://" + (url or "")
    base_host = (urlparse(url).hostname or "").lower()
    seen: set[str] = set()
    scripts_seen: set[str] = set()
    queue: list[str] = [url]
    pages: list[dict] = []
    endpoints: list[dict] = []
    forms: list[dict] = []
    max_pages = max(1, min(int(max_pages or 40), 200))
    with _client(headers, url=url) as cli:
        while queue and len(pages) < max_pages:
            cur = queue.pop(0)
            if cur in seen:
                continue
            seen.add(cur)
            try:
                r = cli.get(cur)
            except Exception:
                continue
            _maybe_record(record, r, cur)
            page = parse_page(r.text)
            pages.append({"url": str(r.url), "status": r.status_code, "title": _title(r.text)})
            for form in page["forms"]:
                action = urljoin(str(r.url), form.get("action") or "")
                if urlparse(action).hostname == base_host:
                    forms.append({"page": str(r.url), "action": action, "method": form["method"], "params": form["params"]})
                    endpoints.append({"url": action, "method": form["method"], "params": form["params"], "kind": "form"})
            for link in page["links"]:
                if len(queue) >= max_pages * 3:
                    break
                full = urljoin(str(r.url), link)
                if urlparse(full).hostname != base_host:
                    continue
                if _is_static_asset_url(full) or any(
                        ext in full.lower() for ext in (".jpg", ".png", ".gif", ".css", ".pdf", ".zip")):
                    continue
                if full not in seen and full not in queue:
                    queue.append(full)
            # 脚本/样式只记录，不进 HTML 页面队列（以前会把 jquery.min.js 当页面爬，白占页数）
            for s in page["scripts"]:
                full = urljoin(str(r.url), s)
                if urlparse(full).hostname == base_host:
                    scripts_seen.add(full)
    return {"url": url, "pages": pages[:max_pages], "forms": forms[:100],
            "endpoints": endpoints[:120], "scanned": len(seen),
            "scripts_count": len(scripts_seen)}


def _title(html: str) -> str:
    m = re.search(r"(?is)<title[^>]*>(.*?)</title>", html or "")
    return re.sub(r"\s+", " ", unescape(m.group(1))).strip()[:160] if m else ""


_PARAM_HINTS = (
    re.compile(r"(?:params|data|body|payload|query)\s*[:=]\s*\{([^{}]{0,600})\}", re.I),
    re.compile(r"name\s*[:=]\s*['\"]([A-Za-z_][\w.-]{0,60})['\"]"),
    re.compile(r"[\"']([A-Za-z_][\w.-]{1,60})[\"']\s*:\s*(?:true|false|null|['\"]|\d)"),
)
_REQ_HINTS = re.compile(r"required\s*[:=]\s*true|必填|必选", re.I)


def extract_params(text: str) -> dict:
    """从 JS/HTML 反推候选参数名（补充静态线索，最终需真实请求验证）。"""
    text = text or ""
    names: list[str] = []
    for pat in _PARAM_HINTS:
        for m in pat.finditer(text):
            blob = m.group(1) if m.groups() else m.group(0)
            for n in re.findall(r"([A-Za-z_][\w.-]{1,60})\s*[:=]", blob):
                if n not in names and n not in ("true", "false", "null", "function", "return", "const"):
                    names.append(n)
            if len(names) >= 120:
                break
    return {
        "params": names[:120],
        "count": len(names[:120]),
        "required_hint": bool(_REQ_HINTS.search(text)),
        "note": "参数来自静态提取，属于线索；按 reverse_from_error 或实测确认",
    }


def detect_auth_gates(html: str, js: str = "") -> dict:
    blob = f"{html or ''}\n{js or ''}"
    ls_keys = sorted(set(re.findall(r"localStorage\.(?:getItem|setItem)\(\s*['\"]([^'\"]+)['\"]", blob)))
    ss_keys = sorted(set(re.findall(r"sessionStorage\.(?:getItem|setItem)\(\s*['\"]([^'\"]+)['\"]", blob)))
    interceptor = []
    if re.search(r"401|unauthorized", blob, re.I):
        interceptor.append("401")
    if re.search(r"errno|status\s*===\s*0|code\s*===\s*401", blob, re.I):
        interceptor.append("code/errno")
    menu_eps = sorted(set(re.findall(r"['\"](/[^'\"\s]*(?:menu|permission|route|router|auth|userInfo|getInfo)[^'\"\s]*)['\"]", blob, re.I)))
    cookies = sorted(set(re.findall(r"document\.cookie[^;\n]*?['\"]([A-Za-z_][\w.-]+)['\"]", blob)))
    return {
        "localStorage_keys": ls_keys[:30],
        "sessionStorage_keys": ss_keys[:30],
        "cookie_checks": cookies[:20],
        "interceptor_signals": interceptor,
        "content_gate_endpoints": menu_eps[:30],
        "note": "用于判断渲染门/拦截器门/内容门，需配合真实请求确认",
    }


def build_perm_tree(js: str) -> dict:
    """从压缩 JS 里尽力还原权限码→路由映射（静态近似，别名链可能更深）。"""
    js = js or ""
    pairs: list[dict] = []
    # userRouteAuth = { KEY: {...} } / route_map: {...}
    for m in re.finditer(r"(?:userRouteAuth|route_map|routeMap)\s*[:=]\s*\{", js):
        seg = js[m.start(): m.start() + 4000]
        for pm in re.finditer(r"([A-Za-z_][\w-]{1,60})\s*:\s*\{[^{}]{0,600}?(?:url|link|path)\s*:\s*['\"]([^'\"]+)['\"]", seg, re.S):
            pairs.append({"perm": pm.group(1), "route": pm.group(2)})
    # permissions = ['a','b']
    perms: list[str] = []
    for m in re.finditer(r"permissions\s*[:=]\s*\[([^\]]{0,800})\]", js):
        perms.extend(re.findall(r"['\"]([^'\"]{2,60})['\"]", m.group(1)))
    uniq: dict[str, dict] = {}
    for p in pairs:
        uniq[p["perm"]] = p
    return {"route_pairs": list(uniq.values())[:80], "permissions": sorted(set(perms))[:80],
            "note": "静态提取近似；压缩变量别名可能需运行时确认"}


def reverse_from_error(url: str, method: str = "POST", data: str | None = None,
                       json_body: Any = None, headers: dict[str, str] | None = None,
                       record=None) -> dict:
    """请求残缺参数，读取服务端错误，提取缺少的参数名提示。"""
    method = (method or "POST").upper()
    if not re.match(r"^https?://", url or "", re.I):
        url = "http://" + (url or "")
    if json_body is not None and data:
        return {"ok": False, "error": "data 与 json_body 只能二选一"}
    try:
        with _client(headers, follow=False, url=url) as cli:
            r = cli.request(method, url, content=data or None,
                            json=json_body if json_body is not None else None)
            _maybe_record(record, r, url)
    except Exception as e:
        return {"ok": False, "error": f"请求失败: {e}"}
    text = r.text[:3000]
    try:
        parsed = r.json()
    except Exception:
        parsed = None

    generic = {
        "required", "missing", "error", "errors", "field", "fields", "param", "params",
        "parameter", "parameters", "message", "msg", "code", "status", "data", "detail",
        "ok", "true", "false", "null", "type", "value", "json", "body", "request",
        "invalid", "bad", "failed", "fail", "empty", "not", "the", "is", "must", "be",
        "provided", "提供", "字段", "参数", "缺少", "必填", "不能", "为空",
    }
    _token_re = re.compile(r"[A-Za-z_][\w.-]{1,60}")
    candidates: list[str] = []

    def add(name: str) -> None:
        if not name or name.lower() in generic or name in candidates:
            return
        if len(candidates) < 20:
            candidates.append(name)

    def scan_blob(blob: str) -> None:
        # 1) "missing required field userName" / "缺少参数 userId"：关键词后跳过通用词取首个标识符
        for m in re.finditer(
            r"(?:missing|required|缺少|必填|未提供|缺少字段|缺少参数|parameter|param|field|字段|参数)",
            blob, re.I,
        ):
            tail = blob[m.end(): m.end() + 120]
            for tok in _token_re.findall(tail)[:8]:
                if tok.lower() not in generic:
                    add(tok)
                    break
        # 2) "userName is required" / "userId 不能为空"
        for m in re.finditer(
            r"([A-Za-z_][\w.-]{1,60})\s*(?:is\s+(?:required|missing|empty)|cannot\s+be\s+empty|不能为空|为必填|是必填)",
            blob, re.I,
        ):
            add(m.group(1))

    if isinstance(parsed, dict):
        # 只扫报错消息类字段的值，避免把 JSON 键名（error/code/msg）误当参数名
        for key in ("error", "error_msg", "errmsg", "message", "msg", "detail",
                    "errors", "missing", "required", "required_fields"):
            if key in parsed:
                val = parsed.get(key)
                scan_blob(_as_plain_text(val))
    if not candidates:
        scan_blob(text)
    return {
        "ok": True, "status": r.status_code, "error_text": text[:800],
        "missing_candidates": candidates[:20],
        "guidance": "候选参数来自服务端报错，请补齐后重发验证；无候选就换残缺字段再试。",
    }


def _as_plain_text(value: Any) -> str:
    """把 JSON 值展平成可扫描文本。"""
    if isinstance(value, dict):
        return " ".join(_as_plain_text(v) for v in value.values())
    if isinstance(value, (list, tuple)):
        return " ".join(_as_plain_text(v) for v in value)
    if value is None:
        return ""
    return str(value)


def _header_dict(extra: dict[str, str] | None) -> dict[str, str]:
    h = {"User-Agent": "Mozilla/5.0 (WUMI Recon)"}
    if extra:
        h.update({str(k): str(v) for k, v in extra.items()})
    return h


def api_recon(url: str, headers: dict[str, str] | None = None, max_pages: int = 40,
              max_routes: int = 20, max_runtime_sec: float = 150.0, record=None,
              use_runtime: bool = False) -> dict:
    """五阶段一站式侦察（静态版）：抓页面→分流→抓 JS/爬 MPA→提参→鉴权门/权限树。

    返回精简接口清单，适合直接交给 worker 继续实证。
    """
    started = time.time()
    url = (url or "").strip()
    if not url:
        return {"ok": False, "error": "url 不能为空"}
    if not re.match(r"^https?://", url, re.I):
        url = "http://" + url
    h = _header_dict(headers)
    result: dict[str, Any] = {"ok": True, "url": url, "phases": {}}
    try:
        with _client(h, url=url) as cli:
            r = cli.get(url)
            _maybe_record(record, r, url)
        html = r.text or ""
        result["status"] = r.status_code
        result["final_url"] = str(r.url)
        result["title"] = _title(html)
        cls = classify_site(html, str(r.url))
        result["classify"] = cls
        page = parse_page(html)
        result["phases"]["static"] = {
            "scripts": page["scripts"][:40], "assets": page["assets"][:30],
            "links": len(page["links"]),
        }

        # JS 分析（所有站型都尝试，MPA 也常暴露接口/密钥）
        js_text = page["inline_js"]
        endpoints: list[dict] = []
        try:
            from app.tools.js_analyzer import analyze_url
            if time.time() - started < max_runtime_sec:
                js = analyze_url(url, max_depth=2, timeout=8.0, max_assets=60, headers=h)
                result["js_summary"] = js.get("summary")
                for ep in (js.get("endpoint_inventory") or [])[:60]:
                    if _is_static_asset_url(str(ep.get("url") or "")):
                        continue
                    endpoints.append({
                        "url": ep.get("url"), "method": ep.get("method", "GET"),
                        "kind": ep.get("kind", "api"), "score": ep.get("score", 0),
                        "tags": ep.get("tags", []), "title": ep.get("title", ""),
                    })
                js_text += (js.get("bundle_text") or "")[:300000]
                js_text += json.dumps(js.get("findings") or [], ensure_ascii=False)[:60000]
        except Exception as e:
            result.setdefault("warnings", []).append(f"js_analyzer: {e}")

        # MPA 爬虫
        crawl = None
        if cls["site_type"] in ("mpa", "hybrid", "unknown") and time.time() - started < max_runtime_sec:
            crawl = crawl_mpa(url, headers=h, max_pages=max_pages, record=record)
            result["phases"]["mpa"] = {
                "pages": len(crawl.get("pages") or []),
                "forms": len(crawl.get("forms") or []),
                "scanned": crawl.get("scanned", 0),
            }
            for ep in crawl.get("endpoints") or []:
                if _is_static_asset_url(str(ep.get("url") or "")):
                    continue
                endpoints.append({"url": ep.get("url"), "method": ep.get("method", "GET"),
                                  "kind": "form", "params": ep.get("params", []), "score": 5})

        # 可选：浏览器运行时收割（Playwright 不可用时优雅降级，不影响静态结果）
        if use_runtime and time.time() - started < max_runtime_sec:
            try:
                from app.wumi import runtime as wumi_runtime
                rt = wumi_runtime.harvest(
                    url, headers=h,
                    max_routes=max(5, min(20, int(max_routes or 20))),
                    max_runtime_sec=max(20.0, max_runtime_sec - (time.time() - started)),
                    record=record,
                )
                result["runtime"] = {
                    k: rt.get(k) for k in
                    ("available", "reason", "title", "requests_seen", "pages_visited",
                     "storage_keys", "crypto_hits", "ws", "react_routes", "elapsed_sec", "errors")
                }
                for ep in rt.get("endpoints") or []:
                    if _is_static_asset_url(str(ep.get("url") or "")):
                        continue
                    endpoints.append({
                        "url": ep.get("url"), "method": ep.get("method", "GET"),
                        "kind": "runtime", "params": ep.get("params") or [],
                        "score": 30 + min(len(ep.get("params") or []), 5), "source": "runtime",
                    })
            except Exception as e:
                result.setdefault("warnings", []).append(f"runtime: {e}")

        # 去重 & 排序（过滤静态资源，避免 jquery.min.js 被当成 upload_endpoint 骗 worker）
        uniq: dict[tuple, dict] = {}
        for ep in endpoints:
            if _is_static_asset_url(str(ep.get("url") or "")):
                continue
            key = (str(ep.get("method", "GET")).upper(), str(ep.get("url", "")))
            if key not in uniq or float(ep.get("score", 0)) > float(uniq[key].get("score", 0)):
                uniq[key] = ep
        ranked = sorted(uniq.values(), key=lambda x: float(x.get("score", 0)), reverse=True)[: max(1, int(max_routes or 20))]
        result["endpoints"] = ranked
        result["phases"]["params"] = extract_params(js_text[:200000])
        try:
            from app.wumi.param_matrix import extract_param_matrix
            result["phases"]["param_matrix"] = extract_param_matrix(js_text[:400000])
        except Exception:
            pass
        result["phases"]["auth_gates"] = detect_auth_gates(html, js_text[:100000])
        result["phases"]["perm_tree"] = build_perm_tree(js_text[:150000])
        result["elapsed_sec"] = round(time.time() - started, 2)
        result["guidance"] = (
            "接口清单只是线索：优先验证列表/详情/导出/管理接口的越权、未授权、注入；"
            "菜单空时按 auth_gates/perm_tree 过内容门；参数不足时用 reverse_from_error。"
        )
        return result
    except Exception as e:
        return {"ok": False, "error": f"api_recon 失败: {type(e).__name__}: {e}", "url": url}
