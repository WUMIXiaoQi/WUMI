"""WUMI 融合层自检（不依赖 LLM / 外网）。运行：
  python tests/test_wumi_selftest.py
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import tempfile
_tmp = Path(tempfile.mkdtemp(prefix="wumi_selftest_"))
os.environ.setdefault("DB_PATH", str(_tmp / "main.db"))
os.environ.setdefault("WORKER_WORK_ROOT", str(_tmp / "work"))
os.environ.setdefault("WUMI_STATE_DB", str(_tmp / "state.db"))
os.environ.setdefault("WUMI_TRAFFIC_DB", str(_tmp / "traffic.db"))

from app.wumi import frontier, recon, resume, skills, state, traffic  # noqa: E402
from app.wumi.tools import WUMI_TOOL_SCHEMAS  # noqa: E402


def test_skills():
    names = skills.skill_names()
    assert len(names) >= 48, len(names)
    assert "sqli" in names and "xss" in names
    assert "sqli" in skills.route_skills("这个接口存在 SQL 注入，参数 id")
    assert "xss" in skills.route_skills("这里有一个反射型 XSS")
    content = skills.load_skill("sqli")
    assert len(content) > 500
    print("OK skills", len(names))


def test_recon_static():
    spa_html = '<html><body><div id="app"></div><script src="/a.js"></script><script></script><script></script></body></html>'
    r = recon.classify_site(spa_html, "http://x/")
    assert r["site_type"] == "spa", r
    mpa_html = ('<html><body><form action="/login.do" method="post">'
                '<input name="username"><input name="password"></form>'
                + ("<p>很长的可见文本内容</p>" * 200) + '</body></html>')
    r2 = recon.classify_site(mpa_html, "http://x/")
    assert r2["site_type"] in ("mpa", "hybrid"), r2
    p = recon.extract_params("const params = { pageNum: 1, pageSize: 20 }; const name = 'orgCode';")
    assert "pageNum" in p["params"], p
    pt = recon.build_perm_tree("userRouteAuth = { MONITOR: { url: '/monitor' } }")
    assert pt["route_pairs"], pt
    gates = recon.detect_auth_gates("<html>401</html>", "localStorage.getItem('token'); fetch('/api/menu/list')")
    assert "token" in gates["localStorage_keys"], gates
    print("OK recon static")


def test_traffic():
    traffic.init()
    ex_id = traffic.record_exchange(
        url="https://demo.example.com/api/user?id=1", method="GET",
        req_headers={"Host": "demo.example.com"}, req_body="",
        resp_headers={"Content-Type": "application/json"}, resp_body='{"name":"admin","secret":"abc123"}',
        status=200, task_id="t1", target_id="tg1",
    )
    assert ex_id
    rows = traffic.search(host="demo.example.com", body_contains="secret")
    assert len(rows) == 1 and rows[0]["id"] == ex_id, rows
    full = traffic.get(ex_id)
    assert full and "abc123" in full["resp_body"]
    print("OK traffic")


def test_state_resume_facts():
    state.init()
    r = state.record_fact("t1", "tg1", "GET /api/user 未授权可读", "confirmed", "200 + data", "1 次")
    assert r["ok"], r
    facts = state.list_facts(task_id="t1", target_id="tg1")
    assert facts and facts[0]["fact"].startswith("GET /api/user")
    resume.save("t1:tg1:0", [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}], 3)
    loaded = resume.load("t1:tg1:0")
    assert loaded and loaded["rounds"] == 3 and len(loaded["messages"]) == 2
    resume.clear("t1:tg1:0")
    assert resume.load("t1:tg1:0") is None
    print("OK state/resume")


def test_frontier():
    records = [{"endpoints": [
        {"method": "GET", "path": "/api/a", "result": "未测"},
        {"method": "POST", "path": "/api/b", "result": "已测无洞"},
    ], "remaining": ""}]
    d = frontier.evaluate(task_id="t1", target_id="tg_f", tgt=None, coverage_records=records)
    assert d["go"] and d["untested"] == 1, d
    frontier.mark_round("tg_f", 1)
    # 未测数没减少（仍为 1）→ 僵尸检测应阻止继续
    d2 = frontier.evaluate(task_id="t1", target_id="tg_f", tgt=None, coverage_records=records)
    assert not d2["go"], d2
    print("OK frontier")


def test_tool_schemas():
    names = {s["function"]["name"] for s in WUMI_TOOL_SCHEMAS}
    for need in ("load_skill", "api_recon", "traffic_search", "traffic_get",
                 "traffic_blob", "record_fact", "search_worker_traces",
                 "acceptance_check"):
        assert need in names, need
    print("OK tools", len(names))


if __name__ == "__main__":
    test_skills()
    test_recon_static()
    test_traffic()
    test_state_resume_facts()
    test_frontier()
    test_tool_schemas()
    print("ALL WUMI SELFTEST PASSED")
