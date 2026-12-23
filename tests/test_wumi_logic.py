"""WUMI 融合层功能测试：技能解析、代理、recon/tools 修复、真续跑、流量。"""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

import pytest

from app.wumi import opsec, recon, resume, skills, state, traffic, tools
from app.wumi import doctrine


class _FakeExecutor:
    def __init__(self):
        self._session_headers = {"X-Test-Session": "1"}
        self._session_cookies = {"sid": "abc"}


class _FakeWorker:
    def __init__(self, target: str, src_type: str = "edusrc"):
        self.target = target
        self.src_type = src_type
        self.target_meta = {"wumi_task_id": "t-test", "wumi_target_id": "tg-test"}
        self.executor = _FakeExecutor()
        self.used: list[tuple[str, int]] = []

    def _mark_tool_used(self, name: str, rnd: int) -> None:
        self.used.append((name, rnd))


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args):  # noqa: D102 - 测试静音
        return

    def _send(self, body: str, ctype: str = "text/html; charset=utf-8", status: int = 200):
        raw = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):  # noqa: N802
        path = urlparse(self.path).path
        if path == "/":
            self._send(
                '<html><head><title>Demo Login</title></head><body>'
                '<div id="app"></div>'
                '<form action="/login.do" method="post">'
                '<input name="username"><input name="password"></form>'
                '<script src="/app.js"></script>'
                '<script>localStorage.getItem("token"); fetch("/api/menu/list");</script>'
                '</body></html>'
            )
        elif path == "/app.js":
            self._send(
                'const baseURL="/api"; const params = { pageNum: 1, pageSize: 20, orgCode: "x" };'
                'function load(){ fetch("/api/menu/list"); fetch("/api/user/list"); }'
                'userRouteAuth = { MONITOR: { url: "/monitor" } };',
                "application/javascript",
            )
        elif path == "/api/menu/list":
            self._send('{"code":401,"msg":"unauthorized"}', "application/json", 401)
        elif path == "/api/user/list":
            self._send('{"rows":[{"name":"张三"}]}', "application/json")
        else:
            self._send("not found", "text/plain", 404)

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(length)
        if urlparse(self.path).path == "/api/incomplete":
            self._send('{"error":"missing required field userName"}', "application/json", 400)
        else:
            self._send("ok", "text/plain")


@pytest.fixture(scope="module")
def demo_server():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.shutdown()
        server.server_close()


def test_skill_frontmatter_and_routing():
    all_skills = skills.list_skills()
    assert len(all_skills) >= 48
    names = skills.skill_names()
    assert "wumi-playbook" in names
    for s in all_skills:
        assert not s["description"].startswith((">-", "|-", ">", "|")), s
    api_jwt = next(s for s in all_skills if s["title"] == "api-auth-jwt")
    assert api_jwt["description"].startswith("API authentication")
    assert "wumi-playbook" in skills.route_skills("按我们的理解、验收标准检查一下")
    assert "wumi-playbook" in skills.route_skills("企业SRC 的生产红线是什么")
    assert "sqli" in skills.route_skills("这个参数有 SQL 注入")
    content = skills.load_skill("wumi-playbook")
    assert "四类死规矩" in content and "生产红线" in content and doctrine.XSS_FIXED_TEXT in content


def test_opsec_proxy_env_and_bypass(monkeypatch):
    monkeypatch.delenv("WUMI_PROXY", raising=False)
    monkeypatch.setenv("WUMI_ACTIVE_PROXY", "socks5h://user:pass@127.0.0.1:1080")
    monkeypatch.delenv("WUMI_PROXY_BYPASS", raising=False)
    assert opsec.active_proxy() == "socks5h://user:pass@127.0.0.1:1080"
    assert opsec.proxy_for_url("https://target.edu.cn/") == "socks5h://user:pass@127.0.0.1:1080"
    assert opsec.proxy_for_url("http://127.0.0.1:8000/") is None
    sub = opsec.subprocess_env({"PATH": "/bin"})
    assert sub["HTTP_PROXY"] == "socks5h://user:pass@127.0.0.1:1080"
    assert "127.0.0.1" in sub["NO_PROXY"]
    st = opsec.status()
    assert st["configured"] is True
    assert "user:pass" not in st["proxy"] and "***" in st["proxy"]
    monkeypatch.delenv("WUMI_ACTIVE_PROXY", raising=False)
    assert opsec.active_proxy() == ""
    assert opsec.proxy_for_url("https://target.edu.cn/") is None


def test_recon_static_fetch_js_and_record(demo_server):
    records: list[dict] = []

    def record(**kw):
        records.append(kw)

    html = (
        '<html><body><div id="app"></div><form action="/login.do" method="post">'
        '<input name="username"></form><script src="/app.js"></script>'
        '<script>localStorage.getItem("token");</script></body></html>'
    )
    cls = recon.classify_site(html, demo_server + "/")
    assert cls["site_type"] in ("spa", "hybrid", "mpa"), cls

    crawl = recon.crawl_mpa(demo_server + "/", max_pages=5, record=record)
    assert crawl["pages"] and any(f["action"].endswith("/login.do") for f in crawl["forms"]), crawl
    assert records, "crawl_mpa 应触发流量录制回调"
    assert any("127.0.0.1" in r["url"] for r in records)

    result = recon.api_recon(demo_server + "/", max_pages=5, max_routes=20, record=record)
    assert result["ok"] is True, result
    assert result["status"] == 200
    assert result["endpoints"], result
    assert any("menu" in str(ep.get("url")) or "user" in str(ep.get("url")) for ep in result["endpoints"])
    assert "token" in (result["phases"].get("auth_gates", {}).get("localStorage_keys") or [])
    assert result["phases"].get("perm_tree", {}).get("route_pairs")

    rev = recon.reverse_from_error(demo_server + "/api/incomplete", method="POST",
                                   json_body={}, record=record)
    assert rev["ok"] is True and rev["status"] == 400
    assert "userName" in rev["missing_candidates"], rev


def test_tools_classify_and_gates_use_passed_url(demo_server):
    traffic.init()
    # worker 自身 target 故意指向不可达地址；传入 url 参数必须真正生效
    worker = _FakeWorker("http://127.0.0.1:1")
    res = tools.dispatch(worker, "classify_site", {"url": demo_server + "/"}, 1)
    assert res and res.get("error") is None, res
    assert res.get("site_type") in ("spa", "hybrid", "mpa"), res
    assert res.get("status") == 200
    assert ("classify_site", 1) in worker.used

    gates = tools.dispatch(worker, "detect_auth_gates", {"url": demo_server + "/"}, 2)
    assert gates and gates.get("error") is None, gates
    assert "token" in gates.get("localStorage_keys", [])
    assert any("menu" in ep for ep in gates.get("content_gate_endpoints", [])), gates
    assert gates.get("js_chars", 0) > 0

    rows = traffic.recent(limit=20, task_id="t-test", target_id="tg-test")
    assert rows, "工具抓取也应写入流量库"
    assert any("127.0.0.1" in (r.get("host") or "") for r in rows)
    st = traffic.stats()
    assert st["total"] >= 1


def test_tools_api_recon_and_acceptance_dispatch(demo_server):
    worker = _FakeWorker(demo_server + "/")
    out = tools.dispatch(worker, "api_recon", {"max_pages": 5, "max_routes": 20}, 1)
    assert out and out.get("ok") is True, out
    assert out.get("endpoints")

    finding = {
        "vuln_type": "unauthorized_access", "title": "t", "target_url": "https://x.example/api",
        "description": "未授权读取接口数据", "steps": ["a"],
        "poc": "curl https://x.example/api", "raw_request": "GET /api HTTP/1.1",
        "raw_response": "HTTP/1.1 200 OK\n{}",
    }
    ent_worker = _FakeWorker("https://x.example", src_type="enterprise")
    check = tools.dispatch(ent_worker, "acceptance_check", {"finding": finding}, 1)
    assert check and check.get("ok") is False
    assert check.get("blockers")
    bad_arg = tools.dispatch(ent_worker, "acceptance_check", {}, 2)
    assert bad_arg.get("ok") is False


def test_resume_large_history_roundtrip(tmp_dir, monkeypatch):
    monkeypatch.setattr(state, "DB_PATH", str(tmp_dir / "state.db"))
    state.init()
    key = "task-big:target-big:0"
    huge = "A" * 800_000
    messages = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "ctx"},
        {"role": "assistant", "content": "a", "tool_calls": [
            {"id": "c1", "type": "function", "function": {"name": "run_shell", "arguments": "{}"}}
        ]},
        {"role": "tool", "tool_call_id": "c1", "content": huge},
        {"role": "assistant", "content": "b" * 5000},
    ] + [{"role": "user", "content": f"round {i}"} for i in range(40)]
    monkeypatch.setattr(state, "_RESUME_MAX_CHARS", 50_000)
    resume.save(key, messages, 12, {"target": "x"})
    loaded = resume.load(key)
    assert loaded is not None, "长历史必须仍能解析（旧实现字符串截断会让 json.loads 失败）"
    assert loaded["rounds"] == 12
    assert loaded["messages"] and loaded["messages"][0]["role"] == "system"
    # 存储内容必须是合法 JSON
    raw = state.load_turn(key)
    assert raw and isinstance(raw["messages"], list)
    resume.clear(key)
    assert resume.load(key) is None


def test_state_counts_and_lists():
    state.init()
    state.record_fact("t-count", "tg-count", "事实A", "confirmed", "证据A", "1次")
    facts = state.list_facts(task_id="t-count", target_id="tg-count")
    assert facts and facts[0]["fact"] == "事实A"
    state.record_step("t-count", "tg-count", 1, "http_request", {"url": "x"}, {"ok": True})
    steps = state.search_steps(task_id="t-count", query="x")
    assert steps
    state.frontier_set("tg-count", 2, 3)
    fr = state.list_frontier()
    assert any(x["target_id"] == "tg-count" and x["rounds"] == 2 for x in fr)
    counts = state.counts()
    assert counts["facts"] >= 1 and counts["steps"] >= 1 and counts["frontier"] >= 1
    turns = state.list_turns()
    assert isinstance(turns, list)
