"""我们的理解 doctrine：EduSRC 与企业SRC 双模式验收器测试。"""
from __future__ import annotations

from app.wumi import doctrine


def _edu_valid_finding() -> dict:
    return {
        "vuln_type": "unauthorized_access",
        "title": "[示例大学] - 教务系统 - 未授权接口可读取学生敏感数据",
        "severity_claimed": "高危",
        "target_url": "https://jw.example.edu.cn/api/student/list",
        "owner": "示例大学（域名/页脚确认）",
        "description": "接口未鉴权，可直接读取学生身份证号码和密码哈希，已取样。",
        "steps": ["直接请求接口", "响应返回真实学生样本"],
        "poc": "curl -s 'https://jw.example.edu.cn/api/student/list?page=1&size=2'",
        "raw_request": "GET /api/student/list?page=1&size=2 HTTP/1.1\nHost: jw.example.edu.cn",
        "raw_response": (
            "HTTP/1.1 200 OK\n\n"
            '{"rows":[{"name":"张三","idCard":"110101199001011234","passwordHash":"$2a$10$abcdef"}]}'
        ),
        "evidence": {"extracted_data_sample": "张三 / 身份证号码 / 密码哈希样本"},
        "kill_chain": [{"method": "接口侦察", "detail": "api_recon 提取接口"}],
        "self_check": {"info_leak_hits_strict_list": True, "is_public_interface": False},
    }


def _enterprise_valid_finding() -> dict:
    return {
        "vuln_type": "rce",
        "title": "[示例集团] - 运维平台 - 命令执行获取服务器权限",
        "severity_claimed": "严重",
        "target_url": "https://ops.example.com/api/exec",
        "owner": "示例集团（域名/证书/页脚确认）",
        "description": "接口存在命令执行，可直接执行 id 并读取服务器权限。",
        "steps": ["构造 cmd 参数请求", "响应返回 uid=0(root)"],
        "poc": "curl -s 'https://ops.example.com/api/exec?cmd=id'",
        "raw_request": "GET /api/exec?cmd=id HTTP/1.1\nHost: ops.example.com",
        "raw_response": "HTTP/1.1 200 OK\n\nuid=0(root) gid=0(root) groups=0(root)",
        "evidence": {"tool_output": "uid=0(root)"},
        "kill_chain": [{"method": "接口发现", "detail": "发现 /api/exec"}],
        "self_check": {},
    }


def test_doctrine_has_both_modes_and_fixed_xss():
    doc = doctrine.get_doctrine()
    assert doc["version"] == doctrine.DOCTRINE_VERSION
    assert doc["fixed_xss_text"] == doctrine.XSS_FIXED_TEXT
    assert "杂鱼～被wu进来了叭ざこ～mi可真是杂鱼呢～ EDUSRC莫言留" in doc["fixed_xss_text"]
    sections = doc["sections"]
    assert sections["common"] and sections["edusrc"] and sections["enterprise"] and sections["opsec"]
    assert any("四类" in item for sec in sections["edusrc"] for item in sec["items"])
    assert any("生产红线" in sec["title"] or "红线" in sec["title"] for sec in sections["enterprise"])
    assert any("WUMI_ACTIVE_PROXY" in item for sec in sections["opsec"] for item in sec["items"])


def test_prompt_blocks_cover_edusrc_and_enterprise():
    edu_worker = doctrine.worker_block("edusrc")
    ent_worker = doctrine.worker_block("enterprise")
    assert doctrine.XSS_FIXED_TEXT in edu_worker
    assert "三选一" in edu_worker
    assert "生产红线" in ent_worker and "sqlmap --dump" in ent_worker
    edu_reviewer = doctrine.reviewer_block("edusrc")
    ent_reviewer = doctrine.reviewer_block("enterprise")
    assert doctrine.XSS_FIXED_TEXT in edu_reviewer
    assert "企业生产红线" in ent_reviewer
    assert "企业报告必含" in doctrine.report_assistant_block("enterprise")
    assert doctrine.XSS_FIXED_TEXT in doctrine.report_assistant_block("edusrc")


def test_valid_edu_finding_passes():
    res = doctrine.acceptance_check(_edu_valid_finding(), "edusrc")
    assert res["ok"] is True, res["blockers"]
    assert res["mode"] == "edusrc"
    assert res["fixed_xss_text"] == doctrine.XSS_FIXED_TEXT


def test_edu_reflected_xss_blocked():
    data = {
        "vuln_type": "reflected_xss",
        "title": "[某校] - 搜索页 - 反射型 XSS",
        "target_url": "https://x.edu.cn/search?q=1",
        "description": "反射型 XSS",
        "steps": ["构造 payload"],
        "poc": "<script>alert(1)</script>",
        "raw_request": "GET /search?q=<script> HTTP/1.1",
        "raw_response": "HTTP/1.1 200 OK",
        "self_check": {"is_reflected_xss": True},
    }
    res = doctrine.acceptance_check(data, "edusrc")
    assert res["ok"] is False
    assert any("反射型 XSS" in b for b in res["blockers"])


def test_edu_info_leak_without_strict_data_blocked():
    data = {
        "vuln_type": "info_leak",
        "title": "[某校] - 接口 - 敏感信息泄露",
        "target_url": "https://x.edu.cn/api/users",
        "description": "接口泄露姓名、手机号、邮箱等敏感信息",
        "steps": ["访问接口"],
        "poc": "curl https://x.edu.cn/api/users",
        "raw_request": "GET /api/users HTTP/1.1",
        "raw_response": 'HTTP/1.1 200 OK\n[{"name":"张三","phone":"13800000000","email":"a@b.c"}]',
        "evidence": {"extracted_data_sample": "姓名 手机号 邮箱"},
        "self_check": {"is_pure_info_leak": True, "info_leak_hits_strict_list": False},
    }
    res = doctrine.acceptance_check(data, "edusrc")
    assert res["ok"] is False
    joined = "；".join(res["blockers"])
    assert "四类" in joined


def test_edu_unauthorized_without_threshold_blocked():
    data = {
        "vuln_type": "unauthorized_access",
        "title": "[某校] - 设备接口 - 未授权访问",
        "target_url": "https://x.edu.cn/api/devices",
        "description": "接口未鉴权返回设备列表",
        "steps": ["访问接口"],
        "poc": "curl https://x.edu.cn/api/devices",
        "raw_request": "GET /api/devices HTTP/1.1",
        "raw_response": 'HTTP/1.1 200 OK\n[{"device":"A1","status":"正常"}]',
        "evidence": {"extracted_data_sample": "设备名称 状态"},
        "self_check": {},
    }
    res = doctrine.acceptance_check(data, "edusrc")
    assert res["ok"] is False
    assert any("三选一" in b for b in res["blockers"])


def test_stored_xss_fixed_text_warning():
    base = {
        "vuln_type": "stored_xss",
        "title": "[某校] - 留言板 - 存储型 XSS",
        "target_url": "https://x.edu.cn/guestbook",
        "description": "留言板存储型 XSS，提交后管理员访问触发",
        "steps": ["提交留言", "再次访问显示"],
        "poc": "curl -X POST https://x.edu.cn/guestbook -d 'content=<script>alert(1)</script>'",
        "raw_request": "POST /guestbook HTTP/1.1\n\ncontent=<script>alert(1)</script>",
        "raw_response": "HTTP/1.1 200 OK\n<script>alert(1)</script>",
        "evidence": {"extracted_data_sample": "落库后原样回显"},
        "self_check": {},
    }
    res1 = doctrine.acceptance_check(base, "edusrc")
    assert any("固定句子" in w for w in res1["warnings"])
    base["poc"] = base["poc"] + f"  # {doctrine.XSS_FIXED_TEXT}"
    base["raw_response"] = base["raw_response"] + doctrine.XSS_FIXED_TEXT
    res2 = doctrine.acceptance_check(base, "edusrc")
    assert not any("固定句子" in w for w in res2["warnings"])


def test_enterprise_valid_rce_passes():
    res = doctrine.acceptance_check(_enterprise_valid_finding(), "enterprise")
    assert res["ok"] is True, res["blockers"]
    assert res["mode"] == "enterprise"


def test_enterprise_redline_destructive_variants_blocked():
    variants = [
        ("sqlmap --dump-all --batch", "sqlmap"),
        ("DELETE FROM users WHERE id=1", "DELETE"),
        ("curl https://ops.example.com/upload -d shell=antsword", "webshell"),
        ("hydra -l admin -P rockyou.txt ssh://1.2.3.4", "爆破"),
    ]
    for poc, keyword in variants:
        data = _enterprise_valid_finding()
        data["poc"] = data["poc"] + "\n" + poc
        res = doctrine.acceptance_check(data, "enterprise")
        assert res["ok"] is False, poc
        joined = "；".join(res["blockers"])
        assert "生产红线" in joined or "红线" in joined, (poc, joined)


def test_enterprise_weak_login_only_blocked():
    data = {
        "vuln_type": "weak_password",
        "title": "[示例集团] - 后台 - 弱口令登录成功",
        "target_url": "https://ops.example.com/login",
        "owner": "示例集团",
        "description": "使用 admin/admin 登录成功，进入个人中心看到菜单",
        "steps": ["打开登录页", "输入弱口令登录"],
        "poc": "curl -d 'user=admin&pass=admin' https://ops.example.com/login",
        "raw_request": "POST /login HTTP/1.1\n\nuser=admin&pass=admin",
        "raw_response": "HTTP/1.1 302 Found\nSet-Cookie: CASTGC=xxx\nLocation: /personal",
        "evidence": {"notes": "登录成功进入个人中心，只看到菜单"},
        "self_check": {},
    }
    res = doctrine.acceptance_check(data, "enterprise")
    assert res["ok"] is False
    joined = "；".join(res["blockers"])
    assert "入场券" in joined or "业务影响" in joined


def test_enterprise_bulk_dump_blocked():
    data = _enterprise_valid_finding()
    data["description"] += " 随后拖库导出全量数据"
    data["poc"] += "\ncurl 'https://ops.example.com/api/export?all=1' -o all.csv"
    res = doctrine.acceptance_check(data, "enterprise")
    assert res["ok"] is False
    assert any("批量导出" in b or "拖全表" in b for b in res["blockers"])


def test_password_reset_with_sms_is_not_a_vuln():
    data = {
        "vuln_type": "logic_flaw",
        "title": "[某校] - 找回密码 - 无需旧密码重置密码",
        "target_url": "https://x.edu.cn/reset",
        "description": "修改密码不需要旧密码，但需要短信验证码验证",
        "steps": ["输入新密码", "短信验证码校验"],
        "poc": "curl -d 'phone=...&code=...' https://x.edu.cn/reset",
        "raw_request": "POST /reset HTTP/1.1",
        "raw_response": "HTTP/1.1 200 OK\n短信验证码校验通过",
        "evidence": {"notes": "需要短信验证码"},
        "self_check": {},
    }
    res = doctrine.acceptance_check(data, "edusrc")
    assert res["ok"] is False
    assert any("第二因素" in b for b in res["blockers"])


def test_acceptance_wrapper_input_supported():
    wrapped = {"finding": _enterprise_valid_finding(), "src_type": "企业src"}
    res = doctrine.acceptance_check(wrapped)
    assert res["ok"] is True and res["mode"] == "enterprise"


def test_invalid_input_returns_error():
    res = doctrine.acceptance_check("not a dict", "edusrc")
    assert res["ok"] is False
    assert res["blockers"]
