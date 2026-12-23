"""WUMI API 集成测试（TestClient，全部落临时 DB）。"""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app


def _client():
    return TestClient(app)


def test_wumi_core_endpoints():
    with _client() as c:
        r = c.get("/api/wumi/about")
        assert r.status_code == 200
        data = r.json()
        assert data["edition"] == "特别版"
        assert data["skills"] >= 48
        assert data["fusion"] == ["WUMI 5.2 特别版"]
        assert "our_understanding" in data["capabilities"]

        r = c.get("/api/wumi/stats")
        assert r.status_code == 200
        st = r.json()
        assert st["ok"] is True and st["skills"] >= 48
        assert "traffic" in st and "facts" in st and "resume" in st

        r = c.get("/api/wumi/doctrine")
        assert r.status_code == 200
        doc = r.json()
        assert doc["ok"] is True
        assert doc["fixed_xss_text"].startswith("杂鱼～被wu进来了")
        assert doc["sections"]["enterprise"] and doc["sections"]["edusrc"]

        r = c.get("/api/wumi/doctor")
        assert r.status_code == 200
        dr = r.json()
        assert dr["version"] == "5.2" and dr["edition"] == "特别版"
        assert dr["skills"]["count"] >= 48
        assert "checks" in dr and "deps" in dr and "proxy" in dr
        assert "api_key" not in str(dr.get("llm", {})).lower()
        names = {x["name"] for x in dr["checks"]}
        assert "模型通道" in names and "反溯源出口" in names

        # 量化统计：能力域 / 准则覆盖 / 活动时序
        st_full = c.get("/api/wumi/stats").json()
        assert len(st_full["skill_domains"]) >= 7
        assert sum(d["count"] for d in st_full["skill_domains"]) >= 48
        assert st_full["doctrine"]["edusrc"]["sections"] >= 1
        assert st_full["doctrine"]["enterprise"]["items"] >= 3
        r = c.get("/api/wumi/timeline", params={"days": 14})
        assert r.status_code == 200
        tl = r.json()
        assert tl["ok"] is True and len(tl["items"]) == 14
        assert set(tl["totals"]) >= {"traffic", "facts", "traces", "total"}

        about = c.get("/api/about").json()
        assert about["source"] == "WUMI 5.2 特别版"
        assert about["author"] == "WUMI 5.2 特别版"


def test_wumi_skills_and_traffic_routes_order():
    with _client() as c:
        r = c.get("/api/wumi/skills")
        assert r.status_code == 200
        skills = r.json()["skills"]
        assert len(skills) >= 48
        assert all(not s["description"].startswith(">-") for s in skills)

        # /skills/search 必须优先于 /skills/{name}，不能被当成技能名
        r = c.get("/api/wumi/skills/search", params={"q": "我们的理解"})
        assert r.status_code == 200
        hits = r.json()
        assert hits["ok"] is True
        assert any(h["title"] == "wumi-playbook" or h["name"] == "wumi-playbook" for h in hits["hits"]), hits

        r = c.get("/api/wumi/skills/wumi-playbook")
        assert r.status_code == 200
        assert "四类死规矩" in r.json()["content"]

        r = c.get("/api/wumi/traffic/recent", params={"limit": 5})
        assert r.status_code == 200
        assert r.json()["ok"] is True
        r = c.get("/api/wumi/traffic/search", params={"host": ""})
        assert r.status_code == 200
        assert r.json()["ok"] is False


def test_wumi_acceptance_api_edu_and_enterprise():
    with _client() as c:
        edu_finding = {
            "vuln_type": "reflected_xss",
            "title": "反射型 XSS",
            "target_url": "https://x.edu.cn/?q=1",
            "description": "反射型 XSS",
            "steps": ["a"],
            "poc": "<script>alert(1)</script>",
            "raw_request": "GET /?q=1 HTTP/1.1",
            "raw_response": "HTTP/1.1 200 OK",
            "self_check": {"is_reflected_xss": True},
        }
        r = c.post("/api/wumi/acceptance/check", json={"finding": edu_finding, "src_type": "edusrc"})
        assert r.status_code == 200
        out = r.json()
        assert out["ok"] is False and out["mode"] == "edusrc"
        assert any("反射型" in b for b in out["blockers"])

        ent_finding = {
            "vuln_type": "rce", "title": "命令执行", "target_url": "https://ops.example.com/api",
            "owner": "示例集团", "description": "命令执行 RCE", "steps": ["curl"],
            "poc": "curl https://ops.example.com/api?cmd=id\nsqlmap --dump-all",
            "raw_request": "GET /api?cmd=id HTTP/1.1",
            "raw_response": "HTTP/1.1 200 OK\nuid=0(root)",
            "kill_chain": [{"method": "探测", "detail": "发现命令执行"}],
        }
        r = c.post("/api/wumi/acceptance/check", json={"finding": ent_finding, "src_type": "enterprise"})
        assert r.status_code == 200
        out = r.json()
        assert out["mode"] == "enterprise"
        assert out["ok"] is False
        assert any("红线" in b for b in out["blockers"])


def test_wumi_memory_endpoints():
    with _client() as c:
        for path in ("/api/wumi/facts", "/api/wumi/traces", "/api/wumi/resume", "/api/wumi/frontier"):
            r = c.get(path)
            assert r.status_code == 200, (path, r.text)
            assert r.json()["ok"] is True
        r = c.get("/api/wumi/resume/not-exist")
        assert r.status_code == 200
        assert r.json()["ok"] is False
        r = c.delete("/api/wumi/resume/not-exist")
        assert r.status_code == 200 and r.json()["deleted"] is True


def test_frontend_serves_built_bundle():
    with _client() as c:
        r = c.get("/")
        assert r.status_code == 200
        assert "WUMI 5.2" in r.text
        # 页面引用的静态资源必须真实存在
        import re
        assets = re.findall(r'(?:src|href)="(/assets/[^"]+)"', r.text)
        assert assets, r.text
        for asset in assets:
            rr = c.get(asset)
            assert rr.status_code == 200, (asset, rr.status_code)
