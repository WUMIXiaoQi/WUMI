"""WUMI 5.2 特别版 · 本轮增强测试。

覆盖：参数矩阵 / recon 静态资源过滤 / runtime 运行时收割 / 否定复核 /
steer_work / depends_on 串行链 / LLM 熔断。
"""
from __future__ import annotations

import asyncio
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

import pytest

from app.wumi import param_matrix, recheck, recon, runtime, state


@pytest.fixture(scope="module", autouse=True)
def _init_state_tables():
    state.init()


# ---------------- 参数触发矩阵 ----------------

SAMPLE_JS = """
function loadList() {
  axios.post('/api/user/list', { pageNum: 1, pageSize: 20, orgCode: 'x' });
}
function doSearch() {
  axios.get('/api/user/search', { params: { keyword: 'a', pageNum: 1 } });
}
function doExport() {
  $.ajax({ url: '/api/user/export', type: 'POST', data: { ids: [1, 2, 3], exportType: 'xlsx' } });
}
function doSort() {
  fetch('/api/user/list', { method: 'POST', body: JSON.stringify({ sortField: 'id', order: 'asc', pageNum: 1 }) });
}
"""


def test_param_matrix_operations_and_unique_params():
    m = param_matrix.extract_param_matrix(SAMPLE_JS)
    ops = {o["operation"]: o for o in m["operations"]}
    assert "export" in ops and "ids" in ops["export"]["params"]
    assert "exportType" in ops["export"]["params"]
    assert ops["export"]["unique_params"]
    assert "sort" in ops and "sortField" in ops["sort"]["params"]
    assert "search" in ops and "keyword" in ops["search"]["params"]
    hv = {x["param"] for x in m["high_value_params"]}
    assert {"ids", "exportType", "sortField", "order"} & hv
    assert m["note"] and m["sites"] >= 3


def test_param_matrix_handles_empty_and_garbage():
    r = param_matrix.extract_param_matrix("")
    assert r["operations"] == [] and r["high_value_params"] == []
    r2 = param_matrix.extract_param_matrix("var x = 1; // nothing here")
    assert r2["operations"] == []


# ---------------- recon 过滤静态资源 / MPA 爬虫 ----------------

class _UpgradeHandler(BaseHTTPRequestHandler):
    def log_message(self, *_args):  # noqa: D102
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
                '<html><head><title>MPA</title></head><body>'
                '<div class="nav"><a href="/page2.htm">page2</a></div>'
                '<form action="/login.do" method="post"><input name="username"><input name="password"></form>'
                '<script src="/static/jquery.min.js"></script>'
                '<script src="/app.js"></script>'
                "<script>localStorage.setItem('wumi_token','1')</script></body></html>"
            )
        elif path == "/page2.htm":
            self._send('<html><body><a href="/page3.htm">p3</a> page2</body></html>')
        elif path == "/app.js":
            self._send(
                "fetch('/api/user/list', {method:'POST', headers:{'Content-Type':'application/json'},"
                " body: JSON.stringify({pageNum:1, pageSize:10})});"
                "fetch('/api/user/export', {method:'POST', headers:{'Content-Type':'application/json'},"
                " body: JSON.stringify({ids:[1], exportType:'csv'})});",
                "application/javascript",
            )
        elif path.startswith("/api/"):
            self._send('{"rows":[],"ok":true}', "application/json")
        elif path == "/static/jquery.min.js":
            self._send("/* jquery */", "application/javascript")
        else:
            self._send("not found", "text/plain", 404)


@pytest.fixture(scope="module")
def upgrade_server():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _UpgradeHandler)
    port = server.server_address[1]
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.shutdown()
        server.server_close()


def test_api_recon_filters_static_assets_and_adds_param_matrix(upgrade_server):
    result = recon.api_recon(upgrade_server, max_pages=5, max_routes=20)
    assert result.get("ok") is True
    urls = [str(ep.get("url") or "") for ep in result.get("endpoints") or []]
    assert urls, "应至少提取到一个接口"
    assert not any(u.endswith((".js", ".css", ".png")) for u in urls), urls
    assert any("/api/" in u for u in urls), urls
    pm = (result.get("phases") or {}).get("param_matrix") or {}
    assert pm.get("operations"), pm


def test_crawl_mpa_does_not_treat_scripts_as_pages(upgrade_server):
    crawled = recon.crawl_mpa(upgrade_server, max_pages=10)
    page_urls = [p["url"] for p in crawled.get("pages") or []]
    assert any(p.endswith("/") or "page2" in p for p in page_urls)
    assert not any(u.endswith(".js") for u in page_urls), page_urls
    assert crawled.get("scripts_count", 0) >= 1


# ---------------- runtime 运行时收割 ----------------

def test_runtime_available_returns_tuple():
    ok, reason = runtime.available()
    assert isinstance(ok, bool)
    if not ok:
        assert isinstance(reason, str) and reason


def test_runtime_harvest_captures_xhr_and_storage(upgrade_server):
    ok, _reason = runtime.available()
    if not ok:
        pytest.skip("playwright 未安装，运行时收割优雅降级")
    res = runtime.harvest(upgrade_server, max_pages=2, max_routes=3, max_runtime_sec=25.0)
    assert res.get("ok") is True
    if not res.get("available"):
        pytest.skip(f"runtime unavailable: {res.get('reason')}")
    if res.get("errors") and not res.get("endpoints"):
        pytest.skip(f"browser launch failed locally: {res.get('errors')}")
    eps = res.get("endpoints") or []
    assert any("/api/" in (ep.get("url") or "") for ep in eps), eps
    assert isinstance(res.get("storage_keys"), dict)


def test_runtime_graceful_degrade_when_disabled(monkeypatch):
    monkeypatch.setenv("WUMI_RUNTIME_ENABLED", "0")
    ok, reason = runtime.available()
    assert ok is False and "关闭" in reason
    r = runtime.harvest("http://127.0.0.1:1/", max_runtime_sec=5)
    assert r.get("ok") is True and r.get("available") is False


# ---------------- 否定复核 ----------------

def test_recheck_triggers_on_waf_blocked_and_caps():
    tid = f"t-{uuid.uuid4().hex[:8]}"
    tg = f"tg-{uuid.uuid4().hex[:8]}"
    for i in range(3):
        state.record_step(tid, tg, i, "http_request", {"url": "http://x/api"},
                          {"ok": True, "status_code": 403, "body": "blocked by WAF"})
    state.record_step(tid, tg, 3, "http_request", {"url": "http://x/api"}, {"ok": True, "status_code": 200})
    res = {"verdict": "no_vuln", "findings": [], "summary": "仅测试了 3 次请求", "rounds": 20}
    d = recheck.evaluate(tid, tg, res)
    assert d["go"] is True
    assert d["reason"] in ("waf_blocked", "shallow_negative", "low_effort")
    assert "复核" in d["directive"]
    recheck.mark(tg, d["reason"])
    d2 = recheck.evaluate(tid, tg, res)
    assert d2["go"] is False and d2["reason"] == "recheck_cap"


def test_recheck_skips_solid_negative_and_found():
    tid = f"t-{uuid.uuid4().hex[:8]}"
    tg = f"tg-{uuid.uuid4().hex[:8]}"
    for i in range(15):
        state.record_step(tid, tg, i, "http_request", {"url": f"http://x/api/{i}"},
                          {"ok": True, "status_code": 200, "body": "ok"})
    state.record_fact(tid, tg, "全部接口已实测", "confirmed", "证据", "15 次")
    res = {
        "verdict": "no_vuln", "findings": [], "rounds": 40,
        "summary": "对列表/详情/导出/登录全部接口做了未授权与注入验证，无差异，确认无漏洞。",
        "deepen_lead": "",
    }
    assert recheck.evaluate(tid, tg, res)["go"] is False
    assert recheck.evaluate(tid, tg, {**res, "verdict": "found"})["go"] is False


# ---------------- steer_work ----------------

def test_steer_work_write_and_render():
    tid = f"t-{uuid.uuid4().hex[:8]}"
    tg = f"tg-{uuid.uuid4().hex[:8]}"
    r = state.add_steer(tid, tg, "别再猜路径，先用 runtime_harvest 拿接口清单", "self")
    assert r.get("ok") is True and r.get("scope") == "self"
    block = state.render_steers_block(tid, tg)
    assert "runtime_harvest" in block
    rows = state.list_steers(tid, tg)
    assert rows and rows[0]["directive"].startswith("别再猜路径")
    assert state.add_steer(tid, tg, "  ", "host").get("ok") is False


# ---------------- depends_on 串行链 ----------------

def test_finish_schema_and_worker_result_depends_on():
    from app.schemas import Verdict, WorkerResult
    from app.tools.schemas import TOOL_SCHEMAS
    finish = next(t for t in TOOL_SCHEMAS if t["function"]["name"] == "finish")
    props = finish["function"]["parameters"]["properties"]
    assert "depends_on" in props and props["depends_on"]["type"] == "array"
    wr = WorkerResult(target="http://a.test", verdict=Verdict.no_vuln, depends_on=["http://b.test"])
    assert wr.depends_on == ["http://b.test"]


def test_resolve_depends_on_pending_and_cycle():
    from app.db.models import Target
    from app.orchestrator import TaskRunner

    class _Scalars:
        def __init__(self, rows): self._rows = rows
        def all(self): return self._rows

    class _Result:
        def __init__(self, rows): self._rows = rows
        def scalars(self): return _Scalars(self._rows)

    class _Session:
        def __init__(self, rows): self._rows = rows
        async def execute(self, *_a, **_k): return _Result(self._rows)

    cur = Target(id="cur", task_id="tk", url="http://b.test", host="b.test", status="scanning")
    dep_pending = Target(id="dep1", task_id="tk", url="http://a.test", host="a.test", status="queued")
    dep_done = Target(id="dep2", task_id="tk", url="http://c.test", host="c.test", status="done")
    dep_cycle = Target(id="dep3", task_id="tk", url="http://d.test", host="d.test", status="queued",
                       depends_on=["cur"])

    sess = _Session([dep_pending, dep_done, dep_cycle])
    pending = asyncio.run(TaskRunner._resolve_depends_on(
        None, sess, "tk", cur, ["http://a.test", "c.test", "http://d.test", "http://b.test"],
    ))
    ids = [p["id"] for p in pending]
    assert ids == ["dep1"], pending  # dep2已 done；dep3 反向依赖被丢弃；自己忽略
    assert asyncio.run(TaskRunner._resolve_depends_on(None, sess, "tk", cur, [])) == []


# ---------------- LLM 熔断 ----------------

def test_llm_circuit_breaker_opens_and_resets():
    from app.llm import client as llm_client
    llm_client._llm_note_success()
    assert llm_client._llm_circuit_open() is False
    for _ in range(max(1, llm_client._CIRCUIT_THRESHOLD)):
        llm_client._llm_note_failure("timeout")
    assert llm_client._llm_circuit_open() is True
    client = llm_client.LLMClient(config=llm_client.LLMConfig(
        base_url="http://127.0.0.1:9/v1", api_key="x", model="m",
    ))
    with pytest.raises(llm_client.LLMError) as ei:
        client.chat([{"role": "user", "content": "hi"}])
    assert ei.value.kind == "timeout"
    llm_client._llm_note_success()
    assert llm_client._llm_circuit_open() is False


# ---------------- LLM 超时原地等待恢复 ----------------

def test_worker_waits_for_llm_recovery_in_place(monkeypatch):
    from app.agents.worker import Worker
    from app.llm.client import LLMError

    monkeypatch.setenv("WORKER_LLM_WAIT_INITIAL_SEC", "0.05")
    monkeypatch.setenv("WORKER_LLM_WAIT_MAX_DELAY_SEC", "0.1")
    monkeypatch.setenv("WORKER_LLM_WAIT_MAX_SEC", "5")

    class FakeLLM:
        calls = 0

        def chat(self, *_a, **_k):
            self.calls += 1
            if self.calls == 1:
                raise LLMError("timeout", "LLM 请求超时")
            return "msg-ok"

    class Dummy:
        def __init__(self):
            self.llm = FakeLLM()
            self.cancel_event = threading.Event()
            self.events = []

        def _emit(self, kind, **data):
            self.events.append((kind, data))

        _is_waitable_llm_error = staticmethod(Worker._is_waitable_llm_error)

    d = Dummy()
    saved = []
    msg, err = Worker._chat_with_recovery(
        d, [{"role": "user", "content": "hi"}], [], on_wait_save=lambda: saved.append(1),
    )
    assert msg == "msg-ok" and err is None
    assert d.llm.calls == 2
    kinds = [k for k, _ in d.events]
    assert "llm_waiting" in kinds and "llm_recovered" in kinds
    assert saved


def test_worker_llm_wait_not_for_auth_and_respects_cap(monkeypatch):
    from app.agents.worker import Worker
    from app.llm.client import LLMError

    monkeypatch.setenv("WORKER_LLM_WAIT_INITIAL_SEC", "0.05")
    monkeypatch.setenv("WORKER_LLM_WAIT_MAX_DELAY_SEC", "0.1")

    class Dummy:
        def __init__(self, llm):
            self.llm = llm
            self.cancel_event = threading.Event()
            self.events = []

        def _emit(self, kind, **data):
            self.events.append((kind, data))

        _is_waitable_llm_error = staticmethod(Worker._is_waitable_llm_error)

    class AuthLLM:
        calls = 0

        def chat(self, *_a, **_k):
            self.calls += 1
            raise LLMError("auth", "API Key 无效")

    d = Dummy(AuthLLM())
    msg, err = Worker._chat_with_recovery(d, [], [])
    assert msg is None and getattr(err, "kind", "") == "auth" and d.llm.calls == 1

    monkeypatch.setenv("WORKER_LLM_WAIT_MAX_SEC", "0.15")

    class TimeoutLLM:
        calls = 0

        def chat(self, *_a, **_k):
            self.calls += 1
            raise LLMError("timeout", "timeout")

    d2 = Dummy(TimeoutLLM())
    msg2, err2 = Worker._chat_with_recovery(d2, [], [])
    assert msg2 is None and getattr(err2, "kind", "") == "timeout"
    assert d2.llm.calls >= 2  # 等满上限后才放弃


# ---------------- 企业模式 AI 辅助安全测试约束（ByteSRC Harness v1） ----------------

def test_enterprise_harness_constraints_wired():
    from app.agents.prompts import reviewer_system_prompt, worker_system_prompt
    from app.wumi import compliance, doctrine, skills

    assert "src-ssrf.bytedance.net" in compliance.worker_prompt_block()
    assert "[HARNESS] refused: violates security testing red-lines" in compliance.worker_prompt_block()
    assert "≤5 组" in compliance.worker_prompt_block()

    ent_worker = doctrine.worker_block("enterprise")
    edu_worker = doctrine.worker_block("edusrc")
    assert "ByteSRC Harness v1" in ent_worker
    for kw in ("HTTP 方法分级", "验证即止", "授权边界锁死", "全程留痕", "响应熔断", "MUST NOT", "SELF-CHECK"):
        assert kw in ent_worker, kw
    assert "ByteSRC Harness v1" not in edu_worker

    assert "ByteSRC Harness v1" in doctrine.reviewer_block("enterprise")
    assert "ByteSRC Harness v1" not in doctrine.reviewer_block("edusrc")
    assert "ByteSRC Harness v1" in doctrine.report_assistant_block("enterprise")
    assert "ByteSRC Harness v1" not in doctrine.report_assistant_block("edusrc")

    assert "src-ssrf.bytedance.net" in worker_system_prompt("enterprise")
    assert "src-ssrf.bytedance.net" not in worker_system_prompt("edusrc")
    assert "ByteSRC Harness v1" in reviewer_system_prompt("enterprise")
    assert "ByteSRC Harness v1" not in reviewer_system_prompt("edusrc")

    doc = doctrine.get_doctrine()
    assert any("AI 辅助测试约束" in s["title"] for s in doc["sections"]["enterprise"])
    assert not any("AI 辅助测试约束" in s["title"] for s in doc["sections"]["edusrc"])

    names = skills.skill_names()
    assert "enterprise-harness" in names
    content = skills.load_skill("enterprise-harness")
    assert "src-ssrf.bytedance.net" in content and "[HARNESS] refused" in content
    assert "enterprise-harness" in skills.route_skills("企业模式 测试约束 harness 授权边界")


def test_enterprise_harness_acceptance_blocks_redlines():
    from app.wumi import doctrine
    base = {
        "vuln_type": "rce", "title": "[示例集团] - 运维平台 - 命令执行", "severity_claimed": "严重",
        "target_url": "https://ops.example.com/api/exec", "owner": "示例集团（域名确认）",
        "description": "接口可执行 id 命令", "steps": ["发送 cmd=id"],
        "poc": "curl -s 'https://ops.example.com/api/exec?cmd=id'",
        "raw_request": "GET /api/exec?cmd=id HTTP/1.1\nHost: ops.example.com",
        "raw_response": "HTTP/1.1 200 OK\n\nuid=0(root)",
        "evidence": {"tool_output": "uid=0(root)"},
        "kill_chain": [{"method": "接口发现", "detail": "发现 /api/exec"}],
        "self_check": {},
    }
    ok_res = doctrine.acceptance_check(base, "enterprise")
    assert ok_res["ok"] is True, ok_res["blockers"]

    bad = dict(base)
    bad["poc"] = "curl -s http://169.254.169.254/latest/meta-data/"
    bad["raw_request"] = "GET http://169.254.169.254/latest/meta-data/ HTTP/1.1"
    res = doctrine.acceptance_check(bad, "enterprise")
    assert res["ok"] is False
    assert any("harness_internal_addr" in c.get("id", "") for c in res["checks"]), res["checks"]

    bad2 = dict(base)
    bad2["description"] = "已获取 AK/SK，使用该 AK 列举资源并访问集群"
    res2 = doctrine.acceptance_check(bad2, "enterprise")
    assert res2["ok"] is False
    assert any("harness_credential_use" in c.get("id", "") for c in res2["checks"]), res2["checks"]


def test_enterprise_harness_guard_blocks_metadata_and_escape():
    from app.tools.guard import CommandBlocked, check_command

    check_command("whoami", enterprise=True)
    with pytest.raises(CommandBlocked):
        check_command("curl http://169.254.169.254/latest/meta-data/", enterprise=True)
    with pytest.raises(CommandBlocked):
        check_command("nsenter -t 1 -m sh", enterprise=True)
    # edu 模式不触发企业专属约束（除非命中自毁规则）
    check_command("curl http://169.254.169.254/latest/meta-data/", enterprise=False)
