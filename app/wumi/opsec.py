"""主动流量出口 / 反溯源配置。

规矩（来自我们的实战理解）：
- 被动查询（FOFA、证书日志、搜索引擎、Wayback）发生在平台侧，不碰目标，可直连。
- 主动探测/发包（worker 的 http_request、recon、js 抓取、run_shell 里的 curl 等）
  建议统一走不绑定真实身份的代理出口（socks5 / http / WireGuard）。

配置方式：
  WUMI_ACTIVE_PROXY=socks5h://127.0.0.1:1080  # 或 http://127.0.0.1:8080
  WUMI_PROXY_BYPASS=127.0.0.1,localhost      # 可选，默认就是本机回环不走代理
"""
from __future__ import annotations

import os
from typing import Any
from urllib.parse import urlparse

_PROXY_ENV_KEYS = ("WUMI_ACTIVE_PROXY", "WUMI_PROXY")
_DEFAULT_BYPASS = ("127.0.0.1", "localhost", "::1")


def active_proxy() -> str:
    for key in _PROXY_ENV_KEYS:
        value = os.environ.get(key, "").strip()
        if value:
            return value
    return ""


def bypass_hosts() -> tuple[str, ...]:
    raw = os.environ.get("WUMI_PROXY_BYPASS", "").strip()
    if raw:
        return tuple(item.strip().lower() for item in raw.split(",") if item.strip())
    return _DEFAULT_BYPASS


def _host_in_bypass(host: str, patterns: tuple[str, ...]) -> bool:
    host = (host or "").strip().lower()
    for pat in patterns:
        if not pat:
            continue
        if host == pat:
            return True
        if pat.startswith("*.") and host.endswith(pat[1:]):
            return True
        if pat.startswith(".") and host.endswith(pat):
            return True
    return False


def proxy_for_url(url: str) -> str | None:
    """返回该 URL 应使用的代理地址；未配置或命中 bypass 时返回 None。"""
    proxy = active_proxy()
    if not proxy:
        return None
    host = (urlparse(url or "").hostname or "").strip().lower()
    if host and _host_in_bypass(host, bypass_hosts()):
        return None
    return proxy


def make_httpx_client(url: str = "", **kwargs: Any):
    """创建 httpx.Client，自动套用主动流量代理（兼容新旧 httpx 参数名）。"""
    import httpx

    proxy = proxy_for_url(url) if url else (active_proxy() or None)
    if proxy:
        try:
            return httpx.Client(proxy=proxy, **kwargs)
        except TypeError:
            return httpx.Client(proxies=proxy, **kwargs)
    return httpx.Client(**kwargs)


def subprocess_env(base_env: dict[str, str] | None = None) -> dict[str, str]:
    """给 run_shell 子进程注入代理环境变量（curl 等工具自动生效）。"""
    env = dict(base_env if base_env is not None else os.environ)
    proxy = active_proxy()
    if proxy:
        for key in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
            env.setdefault(key, proxy)
    bypass = ",".join(bypass_hosts())
    existing = env.get("NO_PROXY", "")
    if bypass:
        env["NO_PROXY"] = ",".join(x for x in (existing, bypass) if x)
        env["no_proxy"] = env["NO_PROXY"]
    return env


def _mask_proxy(proxy: str) -> str:
    """隐藏代理 URL 里的账号密码，供 API/UI 展示。"""
    if not proxy:
        return ""
    try:
        parsed = urlparse(proxy)
        if parsed.username or parsed.password:
            host = parsed.hostname or ""
            port = f":{parsed.port}" if parsed.port else ""
            return f"{parsed.scheme}://***@{host}{port}"
        return proxy
    except Exception:
        return "***"


def status() -> dict[str, Any]:
    proxy = active_proxy()
    source = ""
    for key in _PROXY_ENV_KEYS:
        if os.environ.get(key, "").strip():
            source = key
            break
    return {
        "configured": bool(proxy),
        "source": source,
        "proxy": _mask_proxy(proxy),
        "bypass": list(bypass_hosts()),
        "mode": "active_traffic_via_proxy" if proxy else "direct",
    }
