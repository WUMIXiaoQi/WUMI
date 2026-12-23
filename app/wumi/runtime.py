"""WUMI 5.2 特别版 · 运行时收割（移植自 AutoHunter 新旧对比 §2.1/2.3/2.4/2.9/2.10）。

用 Playwright 起真实浏览器，抓「静态扒包看不到」的东西：
  - XHR/fetch 请求与响应（方法 / URL / 参数 / 请求体 / 状态）
  - CDP WebSocket 帧录制 + 从帧内容反挖 REST 路径
  - 加密参数明文 Hook（JSON.stringify / CryptoJS / JSEncrypt / 国密 sm2-sm4 / encrypt/sign 命名函数）
  - 反调试 bypass（可选）
  - React Fiber 路由补全（可选）
  - localStorage/sessionStorage 键（鉴权渲染门）
  - 点击菜单 / Tab / 链接做轻量路由覆盖

设计约束：
  - Playwright 只是可选依赖：没装 / 没浏览器时 available() 返回 False，harvest() 优雅降级，不影响主流程。
  - 浏览器并发用信号量限制，避免小内存机器被 Chromium 吃爆。
  - 所有抓到的请求/响应通过 record 回调写入 WUMI 流量观测库（与 http_request 同一个库）。
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from typing import Any, Callable
from urllib.parse import parse_qsl, urljoin, urlparse

_STATIC_EXT_RE = re.compile(
    r"\.(?:js|mjs|css|map|png|jpe?g|gif|svg|ico|webp|woff2?|ttf|eot|otf|mp4|mp3|webm|zip|rar|7z|pdf)(?:$|[?#])",
    re.I,
)
_INTERESTING_PATH_RE = re.compile(
    r"(?i)(?:/api/|/admin|/user|/list|/detail|/export|/upload|/file|/login|/auth|/token|"
    r"/search|/query|/save|/update|/delete|/remove|/config|/system|/menu|/role|/order|/export|\.do\b|\.action\b|\.php\b|\.jsp\b)",
)
_WS_PATH_RE = re.compile(r'"(/(?:api|v\d|ws|socket|message|msg|user|chat|order|notice)[\w/{}.:-]{1,120})"')

_RUNTIME_SEM = threading.BoundedSemaphore(int(os.environ.get("WUMI_RUNTIME_CONCURRENCY", "2")))

_PRELOAD_JS = r"""
(() => {
  if (window.__wumiPreload) return;
  window.__wumiPreload = true;
  window.__wumiReqs = window.__wumiReqs || [];
  const push = (o) => { try { if (window.__wumiReqs.length < 400) window.__wumiReqs.push(o); } catch (e) {} };
  const toBody = (b) => {
    if (b == null) return '';
    if (typeof b === 'string') return b.slice(0, 6000);
    try { return JSON.stringify(b).slice(0, 6000); } catch (e) { return String(b).slice(0, 6000); }
  };
  try {
    const of = window.fetch;
    if (of) {
      window.fetch = function (input, init) {
        try {
          const url = typeof input === 'string' ? input : ((input && input.url) || '');
          const method = ((init && init.method) || (input && input.method) || 'GET').toUpperCase();
          push({ u: String(url), m: method, b: toBody(init && init.body) });
        } catch (e) {}
        return of.apply(this, arguments);
      };
    }
  } catch (e) {}
  try {
    const xo = XMLHttpRequest.prototype.open;
    const xs = XMLHttpRequest.prototype.send;
    const xh = XMLHttpRequest.prototype.setRequestHeader;
    XMLHttpRequest.prototype.open = function (m, u) {
      try { this.__wumi = { m: String(m || 'GET').toUpperCase(), u: String(u || ''), h: {} }; } catch (e) {}
      return xo.apply(this, arguments);
    };
    XMLHttpRequest.prototype.setRequestHeader = function (k, v) {
      try { if (this.__wumi && this.__wumi.h) this.__wumi.h[String(k)] = String(v); } catch (e) {}
      return xh.apply(this, arguments);
    };
    XMLHttpRequest.prototype.send = function (body) {
      try {
        const r = this.__wumi || {};
        push({ u: r.u || '', m: r.m || 'GET', b: toBody(body), h: r.h || {} });
      } catch (e) {}
      return xs.apply(this, arguments);
    };
  } catch (e) {}
})();
"""

_CRYPTO_HOOK_JS = r"""
(() => {
  if (window.__wumiCryptoHook) return;
  window.__wumiCryptoHook = true;
  window.__wumiCrypto = window.__wumiCrypto || [];
  const log = (fn, args) => {
    try {
      if (window.__wumiCrypto.length >= 200) return;
      const texts = [];
      for (const a of args) {
        if (a == null) continue;
        if (typeof a === 'string') texts.push(a.slice(0, 4000));
        else { try { texts.push(JSON.stringify(a).slice(0, 4000)); } catch (e) {} }
      }
      if (texts.length) window.__wumiCrypto.push({ fn: fn, t: texts.join(' | ').slice(0, 6000) });
    } catch (e) {}
  };
  const wrapFn = (obj, name, label) => {
    try {
      if (!obj || typeof obj[name] !== 'function') return;
      const orig = obj[name];
      obj[name] = function () {
        try { log(label, Array.prototype.slice.call(arguments, 0, 3)); } catch (e) {}
        return orig.apply(this, arguments);
      };
    } catch (e) {}
  };
  try {
    const str = window.JSON.stringify;
    if (str) {
      window.JSON.stringify = function (v, r, s) {
        try {
          if (v && typeof v === 'object' && !Array.isArray(v)) {
            const ks = Object.keys(v);
            if (ks.length <= 40) log('JSON.stringify(obj)', [v]);
          }
        } catch (e) {}
        return str.call(window.JSON, v, r, s);
      };
    }
  } catch (e) {}
  try { if (window.CryptoJS && window.CryptoJS.AES) wrapFn(window.CryptoJS.AES, 'encrypt', 'CryptoJS.AES.encrypt'); } catch (e) {}
  try { if (window.CryptoJS && window.CryptoJS.DES) wrapFn(window.CryptoJS.DES, 'encrypt', 'CryptoJS.DES.encrypt'); } catch (e) {}
  try { if (window.JSEncrypt) wrapFn(window.JSEncrypt.prototype, 'encrypt', 'JSEncrypt.encrypt'); } catch (e) {}
  try { if (window.JSEncrypt) wrapFn(window.JSEncrypt.prototype, 'setPublicKey', 'JSEncrypt.setPublicKey'); } catch (e) {}
  try { if (window.sm2) wrapFn(window.sm2, 'doEncrypt', 'sm2.doEncrypt'); } catch (e) {}
  try { if (window.sm4) { wrapFn(window.sm4, 'encrypt', 'sm4.encrypt'); } } catch (e) {}
  try {
    for (const k of Object.keys(window)) {
      if (/^(encrypt|encryptData|doEncrypt|sign|signData|getSign)$/i.test(k) && typeof window[k] === 'function') {
        wrapFn(window, k, 'window.' + k);
      }
    }
  } catch (e) {}
})();
"""

_ANTI_DEBUG_JS = r"""
(() => {
  try {
    if (window.__wumiAntiDebug) return;
    window.__wumiAntiDebug = true;
    const realSetInterval = window.setInterval;
    window.setInterval = function (fn, delay) {
      try {
        const src = (typeof fn === 'function') ? Function.prototype.toString.call(fn) : String(fn || '');
        if (/debugger/i.test(src)) {
          const noop = function () {};
          return realSetInterval(noop, 1000);
        }
      } catch (e) {}
      return realSetInterval.apply(this, arguments);
    };
    const realFunction = Function;
    window.Function = new Proxy(realFunction, {
      construct: function (target, args) {
        try {
          if (args && args.length && /debugger/i.test(String(args[args.length - 1] || ''))) {
            return function () {};
          }
        } catch (e) {}
        return Reflect.construct(target, args);
      },
      apply: function (target, thisArg, args) {
        try {
          if (args && args.length && /debugger/i.test(String(args[args.length - 1] || ''))) {
            return function () {};
          }
        } catch (e) {}
        return Reflect.apply(target, thisArg, args);
      },
    });
  } catch (e) {}
})();
"""

_REACT_ROUTES_JS = r"""
(() => {
  try {
    const out = new Set();
    const walk = (node, depth) => {
      if (!node || depth > 60 || out.size >= 120) return;
      if (typeof node === 'string') {
        if (/^\/[A-Za-z0-9_\-\/:]{1,80}$/.test(node)) out.add(node);
        return;
      }
      if (Array.isArray(node)) { node.slice(0, 120).forEach((x) => walk(x, depth + 1)); return; }
      if (typeof node === 'object') {
        if (typeof node.path === 'string' && node.path) out.add(node.path);
        if (node.route && typeof node.route.path === 'string') out.add(node.route.path);
        for (const k of ['children', 'props', 'memoizedProps', 'return', 'sibling', 'child', 'stateNode', 'routes']) {
          try { if (node[k]) walk(node[k], depth + 1); } catch (e) {}
        }
      }
    };
    const root = document.querySelector('#root, #app, #__next, [data-reactroot]') || document.body;
    for (const k in root) {
      if (k.indexOf('__reactContainer$') === 0 || k.indexOf('__reactFiber$') === 0) walk(root[k], 0);
    }
    return Array.from(out).slice(0, 100);
  } catch (e) { return []; }
})();
"""


def _find_browser_executable() -> str:
    """尽量复用本机已下载的 Chromium（playwright 版本与浏览器缓存版本对不上时也能跑）。"""
    env_path = os.environ.get("WUMI_BROWSER_PATH") or os.environ.get("CHROMIUM_PATH") or ""
    if env_path and os.path.exists(env_path):
        return env_path
    try:
        from pathlib import Path
        import glob
        roots = []
        cache = os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or ""
        if cache:
            roots.append(Path(cache))
        roots.append(Path.home() / ".cache" / "ms-playwright")
        if os.environ.get("LOCALAPPDATA"):
            roots.append(Path(os.environ["LOCALAPPDATA"]) / "ms-playwright")
        patterns = [
            "chromium-*/chrome-linux*/chrome",
            "chromium_headless_shell-*/chrome-headless-shell-linux64/chrome-headless-shell",
            "chromium-*/chrome-win*/chrome.exe",
            "chromium_headless_shell-*/chrome-win*/headless_shell.exe",
            "chromium_headless_shell-*/chrome-win*/chrome-headless-shell.exe",
        ]
        for root in roots:
            if not root.exists():
                continue
            for pat in patterns:
                hits = sorted(glob.glob(str(root / pat)), reverse=True)
                for h in hits:
                    if os.path.isfile(h):
                        return h
    except Exception:
        pass
    return ""


def available() -> tuple[bool, str]:
    """检查 Playwright 是否可导入。只在调用时才 import，避免变成硬依赖。"""
    if os.environ.get("WUMI_RUNTIME_ENABLED", "1").strip().lower() in {"0", "false", "no", "off"}:
        return False, "运行时收割已被 WUMI_RUNTIME_ENABLED 关闭"
    try:
        import playwright.sync_api  # noqa: F401
    except Exception as exc:  # pragma: no cover - 取决于环境
        return False, f"未安装 playwright（{type(exc).__name__}）；可 pip install playwright 后使用"
    return True, ""


def _parse_cookie_header(cookie: str, url: str) -> list[dict[str, Any]]:
    host = urlparse(url).hostname or ""
    out: list[dict[str, Any]] = []
    if not cookie or not host:
        return out
    for part in cookie.split(";"):
        if "=" not in part:
            continue
        k, _, v = part.partition("=")
        k, v = k.strip(), v.strip()
        if k:
            out.append({"name": k, "value": v, "domain": host, "path": "/"})
    return out


def _params_of(url: str, body: str) -> list[str]:
    names: list[str] = []
    try:
        qs = urlparse(url).query
        for k, _ in parse_qsl(qs, keep_blank_values=True):
            if k and k not in names:
                names.append(k)
    except Exception:
        pass
    if body:
        try:
            obj = json.loads(body)
            if isinstance(obj, dict):
                for k in obj.keys():
                    if isinstance(k, str) and k not in names:
                        names.append(k)
            elif isinstance(obj, str) and "=" in obj:
                for k, _ in parse_qsl(obj, keep_blank_values=True):
                    if k and k not in names:
                        names.append(k)
        except Exception:
            if "=" in body:
                for k, _ in parse_qsl(body, keep_blank_values=True):
                    if k and k not in names:
                        names.append(k)
    return names[:40]


def _is_same_host(url: str, host: str) -> bool:
    try:
        h = (urlparse(url).hostname or "").lower()
        return not host or not h or h == host or h.endswith("." + host) or host.endswith("." + h)
    except Exception:
        return False


def _is_static(url: str) -> bool:
    try:
        path = urlparse(url).path or ""
        return bool(_STATIC_EXT_RE.search(path))
    except Exception:
        return False


def _endpoint_score(ep: dict[str, Any]) -> float:
    score = 0.0
    if ep.get("method") not in ("GET", ""):
        score += 12
    if ep.get("params"):
        score += 10 + min(len(ep["params"]), 8)
    if _INTERESTING_PATH_RE.search(ep.get("url", "")):
        score += 20
    if ep.get("body"):
        score += 6
    return score


def harvest(
    url: str,
    cookie: str = "",
    headers: dict[str, str] | None = None,
    max_pages: int = 10,
    max_routes: int = 20,
    max_runtime_sec: float = 150.0,
    enable_crypto_hook: bool = False,
    enable_anti_debug: bool = False,
    enable_react_routes: bool = False,
    record_ws: bool = True,
    record: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """起浏览器做运行时收割；返回精简结构。不可用时优雅降级。"""
    started = time.monotonic()
    url = (url or "").strip()
    if not url:
        return {"ok": False, "available": False, "error": "url 不能为空"}
    if not re.match(r"^https?://", url, re.I):
        url = "http://" + url
    ok, reason = available()
    if not ok:
        return {
            "ok": True, "available": False, "url": url, "reason": reason,
            "guidance": "运行时收割不可用：继续用 api_recon / analyze_javascript / http_request 走静态+直连路线。",
        }
    max_pages = max(1, min(int(max_pages or 10), 40))
    max_routes = max(1, min(int(max_routes or 20), 60))
    max_runtime_sec = max(10.0, min(float(max_runtime_sec or 150.0), 300.0))

    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:
        return {"ok": True, "available": False, "url": url, "reason": f"playwright 导入失败: {exc}"}

    host = (urlparse(url).hostname or "").lower()
    ua = os.environ.get(
        "WUMI_RUNTIME_UA",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    )
    seen_reqs: dict[tuple[str, str], dict[str, Any]] = {}
    ws_urls: list[str] = []
    ws_frames: list[dict[str, Any]] = []
    ws_paths: set[str] = set()
    storage_keys: dict[str, list[str]] = {"localStorage": [], "sessionStorage": []}
    crypto_hits: dict[str, dict[str, Any]] = {}
    react_routes: list[str] = []
    pages_visited: list[str] = []
    titles: list[str] = []
    errors: list[str] = []

    def _record_exchange(url_: str, method_: str, req_headers, req_body, resp_headers, resp_body, status):
        if not record:
            return
        try:
            record(url=url_, method=method_, req_headers=req_headers or {}, req_body=req_body or "",
                   resp_headers=resp_headers or {}, resp_body=resp_body or "", status=status)
        except Exception:
            pass

    def _collect_reqs(reqs: list[dict[str, Any]], base_url: str, responses: dict[str, dict[str, Any]]):
        for r in reqs or []:
            try:
                u = str(r.get("u") or "").strip()
                if not u:
                    continue
                full = urljoin(base_url, u)
                if not _is_same_host(full, host):
                    continue
                method = str(r.get("m") or "GET").upper()
                body = str(r.get("b") or "")
                key = (method, re.sub(r"(\?|&).*$", "", full)[:300])
                if key in seen_reqs:
                    continue
                path = urlparse(full).path or "/"
                if _is_static(path):
                    continue
                info = responses.get(full) or {}
                seen_reqs[key] = {
                    "url": full[:500], "method": method, "params": _params_of(full, body),
                    "body": body[:300] if body else "", "status": info.get("status"),
                    "content_type": (info.get("content_type") or "")[:80], "source": "runtime",
                }
            except Exception:
                continue

    def _collect_page_state(page):
        try:
            data = page.evaluate(
                """() => ({
                    reqs: (window.__wumiReqs || []).splice(0),
                    crypto: (window.__wumiCrypto || []).splice(0),
                    ls: Object.keys(window.localStorage || {}),
                    ss: Object.keys(window.sessionStorage || {}),
                    href: location.href,
                    title: document.title || '',
                })"""
            )
        except Exception:
            return
        _collect_reqs(data.get("reqs") or [], data.get("href") or url, {})
        for k in data.get("ls") or []:
            if isinstance(k, str) and k not in storage_keys["localStorage"]:
                storage_keys["localStorage"].append(k[:80])
        for k in data.get("ss") or []:
            if isinstance(k, str) and k not in storage_keys["sessionStorage"]:
                storage_keys["sessionStorage"].append(k[:80])
        for item in data.get("crypto") or []:
            try:
                fn = str(item.get("fn") or "")[:80]
                txt = str(item.get("t") or "")[:4000]
                if not fn or not txt:
                    continue
                bucket = crypto_hits.setdefault(fn, {"fn": fn, "samples": [], "count": 0})
                bucket["count"] += 1
                if len(bucket["samples"]) < 6 and txt not in bucket["samples"]:
                    bucket["samples"].append(txt)
            except Exception:
                continue
        t = str(data.get("title") or "").strip()
        if t and t not in titles:
            titles.append(t[:120])
        href = str(data.get("href") or "")
        if href and href not in pages_visited:
            pages_visited.append(href[:300])

    def _remaining() -> float:
        return max_runtime_sec - (time.monotonic() - started)

    with _RUNTIME_SEM:
        pw = None
        browser = None
        try:
            pw = sync_playwright().start()
            launch_args = ["--no-sandbox", "--disable-dev-shm-usage", "--ignore-certificate-errors",
                           "--disable-gpu", "--disable-extensions", "--mute-audio"]
            browser = pw.chromium.launch(
                headless=True, args=launch_args,
                executable_path=_find_browser_executable() or None,
            )
            ctx = browser.new_context(
                ignore_https_errors=True, user_agent=ua, viewport={"width": 1440, "height": 900},
            )
            if headers:
                hh = {str(k): str(v) for k, v in headers.items() if str(k).lower() not in ("cookie",)}
                if hh:
                    try:
                        ctx.set_extra_http_headers(hh)
                    except Exception:
                        pass
            cookies = _parse_cookie_header(cookie, url)
            if cookies:
                try:
                    ctx.add_cookies(cookies)
                except Exception:
                    pass
            ctx.add_init_script(_PRELOAD_JS)
            if enable_crypto_hook:
                ctx.add_init_script(_CRYPTO_HOOK_JS)
            if enable_anti_debug:
                ctx.add_init_script(_ANTI_DEBUG_JS)
            page = ctx.new_page()
            page.set_default_timeout(8000)
            responses: dict[str, dict[str, Any]] = {}

            def _on_response(resp):
                try:
                    req = resp.request
                    rtype = req.resource_type
                    if rtype not in ("xhr", "fetch", "document", "websocket"):
                        return
                    u = resp.url
                    if not _is_same_host(u, host) or _is_static(u):
                        return
                    ctype = (resp.headers or {}).get("content-type", "")
                    body_text = ""
                    if rtype in ("xhr", "fetch") and ("json" in ctype.lower() or "text" in ctype.lower()):
                        try:
                            if int(resp.headers.get("content-length") or 0) < 300_000:
                                body_text = resp.text()[:100_000]
                        except Exception:
                            body_text = ""
                    responses[u] = {"status": resp.status, "content_type": ctype, "body": body_text}
                    _record_exchange(u, req.method, req.headers, req.post_data or "", resp.headers, body_text,
                                     resp.status)
                except Exception:
                    pass

            page.on("response", _on_response)

            cdp = None
            if record_ws:
                try:
                    cdp = ctx.new_cdp_session(page)
                    cdp.send("Network.enable")

                    def _on_ws_created(ev):
                        try:
                            ws_urls.append(str(ev.get("url") or "")[:500])
                        except Exception:
                            pass

                    def _on_ws_frame(ev, direction):
                        try:
                            if len(ws_frames) >= 200:
                                return
                            payload = str((ev.get("response") or {}).get("payloadData") or "")[:4000]
                            ws_frames.append({"dir": direction, "payload": payload})
                            for m in _WS_PATH_RE.finditer(payload):
                                ws_paths.add(m.group(1)[:200])
                        except Exception:
                            pass

                    cdp.on("Network.webSocketCreated", _on_ws_created)
                    cdp.on("Network.webSocketFrameSent", lambda ev: _on_ws_frame(ev, "send"))
                    cdp.on("Network.webSocketFrameReceived", lambda ev: _on_ws_frame(ev, "recv"))
                except Exception as exc:
                    errors.append(f"cdp: {type(exc).__name__}")

            # 首次导航
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=min(20000, int(_remaining() * 1000)))
            except Exception as exc:
                errors.append(f"goto: {type(exc).__name__}: {str(exc)[:120]}")
            try:
                page.wait_for_load_state("networkidle", timeout=min(6000, int(_remaining() * 1000)))
            except Exception:
                pass
            _collect_page_state(page)
            if enable_react_routes:
                try:
                    rr = page.evaluate(_REACT_ROUTES_JS)
                    for x in rr or []:
                        if isinstance(x, str) and x not in react_routes:
                            react_routes.append(x[:120])
                except Exception:
                    pass

            # 轻量路由覆盖：同源链接 + 菜单项 + 按钮，受 max_routes / max_runtime_sec / max_pages 约束
            visited_routes: set[str] = {urlparse(page.url or url).path}
            nav_candidates: list[str] = []
            try:
                nav_candidates = page.evaluate(
                    """() => {
                        const out = [];
                        const seen = new Set();
                        const add = (s) => { if (s && !seen.has(s) && out.length < 60) { seen.add(s); out.push(s); } };
                        document.querySelectorAll('a[href]').forEach((a) => {
                            const h = a.getAttribute('href') || '';
                            if (!h || h.startsWith('javascript:') || h.startsWith('#') || h.startsWith('mailto:')) return;
                            add(h);
                        });
                        document.querySelectorAll('[data-path],[data-url],[data-href]').forEach((el) => {
                            add(el.getAttribute('data-path') || el.getAttribute('data-url') || el.getAttribute('data-href'));
                        });
                        return {links: out, buttons: document.querySelectorAll('button, [role=menuitem], [role=tab], .el-menu-item, .ant-menu-item').length};
                    }"""
                )
            except Exception:
                nav_candidates = {}
            links = (nav_candidates or {}).get("links") if isinstance(nav_candidates, dict) else []
            for href in (links or [])[: max_routes * 2]:
                if len(visited_routes) >= max_routes or _remaining() <= 2 or len(pages_visited) >= max_pages:
                    break
                try:
                    full = urljoin(page.url or url, str(href))
                    if not _is_same_host(full, host):
                        continue
                    p = urlparse(full).path
                    if not p or p in visited_routes or _is_static(p):
                        continue
                    visited_routes.add(p)
                    page.goto(full, wait_until="domcontentloaded", timeout=min(8000, int(_remaining() * 1000)))
                    try:
                        page.wait_for_load_state("networkidle", timeout=min(2500, int(_remaining() * 1000)))
                    except Exception:
                        pass
                    _collect_page_state(page)
                except Exception:
                    continue

            # 按钮点击（只点前几个，抓点击触发的 XHR）
            btn_clicked = 0
            try:
                handles = page.query_selector_all("button, [role=menuitem], [role=tab], .el-menu-item, .ant-menu-item")
                for h in handles[: min(8, max_routes)]:
                    if _remaining() <= 2 or btn_clicked >= 8:
                        break
                    try:
                        if not h.is_visible() or not h.is_enabled():
                            continue
                        h.click(timeout=2000)
                        page.wait_for_timeout(350)
                        btn_clicked += 1
                        _collect_page_state(page)
                    except Exception:
                        continue
            except Exception:
                pass

            _collect_page_state(page)
            if cdp is not None:
                try:
                    cdp.detach()
                except Exception:
                    pass
        except Exception as exc:
            errors.append(f"runtime: {type(exc).__name__}: {str(exc)[:160]}")
        finally:
            try:
                if browser is not None:
                    browser.close()
            except Exception:
                pass
            try:
                if pw is not None:
                    pw.stop()
            except Exception:
                pass

    endpoints = sorted(seen_reqs.values(), key=_endpoint_score, reverse=True)[:30]
    crypto_list = sorted(crypto_hits.values(), key=lambda x: -x.get("count", 0))[:20]
    elapsed = round(time.monotonic() - started, 2)
    result: dict[str, Any] = {
        "ok": True, "available": True, "url": url,
        "title": titles[0] if titles else "",
        "pages_visited": len([p for p in pages_visited if p]),
        "requests_seen": len(seen_reqs),
        "endpoints": endpoints,
        "ws": {
            "urls": ws_urls[:20],
            "frames": ws_frames[:60],
            "ws_message_paths": sorted(ws_paths)[:40],
        },
        "crypto_hits": crypto_list,
        "storage_keys": storage_keys,
        "react_routes": react_routes[:60],
        "auth_gates": {
            "localStorage_keys": storage_keys["localStorage"][:30],
            "sessionStorage_keys": storage_keys["sessionStorage"][:30],
            "note": "运行时读到的存储键，可辅助判断鉴权渲染门",
        },
        "elapsed_sec": elapsed,
        "errors": errors[:5],
        "guidance": (
            "端点是运行时捕获线索：重点验证列表/详情/导出/管理接口的未授权、越权、注入；"
            "crypto_hits 是加密前的明文字段名，可用 http_request 复放验证；"
            "ws_message_paths 是 WebSocket 帧里夹带的 REST 路径。"
        ),
    }
    return result
