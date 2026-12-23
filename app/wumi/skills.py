"""WUMI 5.2 特别版 能力资产库 + 场景路由。

能力来源：skills/<name>/SKILL.md（专项能力 + 方法论 + 作战总纲）。
路由为纯本地关键词匹配，不调用任何外部 API。
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[2]
SKILLS_DIR = _ROOT / "skills"

# 每个 scene 对应的专项能力
SCENE_SKILLS: dict[str, tuple[str, ...]] = {
    "recon": ("recon", "api-recon", "recon-sec"),
    "web": (
        "sqli", "xss", "ssrf", "ssti", "xxe", "cmd-injection", "path-traversal",
        "file-upload", "file-access", "cors", "crlf-injection", "csv-injection",
        "el-injection", "http-param-pollution", "websocket", "web-cache-deception",
        "clickjacking", "open-redirect",
    ),
    "api": (
        "api-sec", "api-bola", "api-auth-jwt", "graphql", "http-param-pollution",
        "prototype-pollution", "nosql", "type-juggling", "websocket",
    ),
    "auth": ("auth-bypass", "auth-sec", "jwt-oauth", "oauth-oidc", "saml", "csrf", "api-auth-jwt"),
    "logic": ("business-logic", "business-logic-vuln", "idor", "api-bola", "race-condition", "type-juggling", "unauthorized-services"),
    "audit": ("injection-checking", "dependency-confusion", "insecure-scm", "deserialization", "jndi"),
    "crypto": ("auth-sec", "api-auth-jwt", "jwt-oauth"),
    "reverse": ("recon-sec",),
    "ir": ("recon-sec",),
    "general": ("recon", "api-recon", "injection-checking"),
}

# 技能域（用于中枢量化可视化；每个技能只归一个主域）
SKILL_DOMAINS: dict[str, tuple[str, ...]] = {
    "侦察测绘": ("recon", "api-recon", "recon-sec"),
    "注入与执行": (
        "sqli", "nosql", "cmd-injection", "ssti", "el-injection", "xxe", "xslt",
        "crlf-injection", "csv-injection", "file-upload", "file-access",
        "path-traversal", "deserialization", "jndi", "ssrf",
    ),
    "认证与授权": (
        "auth-bypass", "auth-sec", "jwt-oauth", "api-auth-jwt", "oauth-oidc",
        "saml", "csrf", "type-juggling",
    ),
    "接口与协议": (
        "api-sec", "api-bola", "graphql", "websocket", "http-param-pollution",
        "request-smuggling", "web-cache-deception", "prototype-pollution",
        "insecure-scm", "dependency-confusion",
    ),
    "逻辑与业务": (
        "business-logic", "business-logic-vuln", "idor", "race-condition",
        "unauthorized-services",
    ),
    "客户端与边界": ("xss", "cors", "clickjacking", "open-redirect"),
    "综合与总纲": ("hack", "injection-checking", "wumi-playbook"),
}


def skill_domains() -> list[dict]:
    """按域统计技能覆盖度，返回 [{name,count,ratio,skills}]。"""
    names = set(skill_names())
    used: set[str] = set()
    out: list[dict] = []
    for domain, members in SKILL_DOMAINS.items():
        hit = sorted(set(members) & names)
        used.update(hit)
        out.append({"name": domain, "count": len(hit), "skills": hit})
    extra = sorted(names - used)
    if extra:
        out.append({"name": "综合实战", "count": len(extra), "skills": extra})
    total = len(names) or 1
    for item in out:
        item["ratio"] = round(item["count"] / total * 100, 1)
    return out


# 精确关键词 → 技能（优先级高于宽泛 scene）
DIRECT_SKILL_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("enterprise-harness", re.compile(r"enterprise[-_ ]?harness|ByteSRC\s*Harness|AI\s*辅助.*(?:安全)?测试|测试约束|授权边界|最小化验证|最小化.*无害|验证即止|响应熔断|全程留痕|无害化.*执行|企业.*(?:约束|边界|红线)", re.I)),
    ("wumi-playbook", re.compile(r"我们的理解|我们的规矩|作战总纲|wumi[-_ ]?playbook|doctrine|验收标准|提交前.*自检|报告口径|生产红线|企业.*红线", re.I)),
    ("sqli", re.compile(r"\bsqli\b|sql\s*注入|sql\s*injection|union\s+select|盲注|报错注入", re.I)),
    ("xss", re.compile(r"\bxss\b|跨站脚本|反射型|存储型|dom\s*xss", re.I)),
    ("ssrf", re.compile(r"\bssrf\b|服务端请求伪造|请求伪造", re.I)),
    ("ssti", re.compile(r"\bssti\b|模板注入|template\s*injection", re.I)),
    ("xxe", re.compile(r"\bxxe\b|xml\s*外部实体|外部实体注入", re.I)),
    ("cmd-injection", re.compile(r"\bcmd\s*injection\b|命令注入|rce|远程命令执行|os\s*command", re.I)),
    ("path-traversal", re.compile(r"path\s*traversal|目录穿越|路径穿越|\.\./|lfi|\.\.\\", re.I)),
    ("file-upload", re.compile(r"文件上传|upload|webshell|getshell", re.I)),
    ("file-access", re.compile(r"任意文件|文件读取|file\s*access|arbitrary\s*file", re.I)),
    ("idor", re.compile(r"\bidor\b|越权|未授权访问|对象级|bola|bfla", re.I)),
    ("api-bola", re.compile(r"\bbola\b|对象级授权", re.I)),
    ("api-auth-jwt", re.compile(r"\bapi\b.*\bjwt\b|\bjwt\b.*\bapi\b|api\s*认证", re.I)),
    ("jwt-oauth", re.compile(r"\bjwt\b|\boauth\b|令牌|token\s*伪造|jku|x5u", re.I)),
    ("oauth-oidc", re.compile(r"\boauth\b|\boidc\b|openid", re.I)),
    ("graphql", re.compile(r"\bgraphql\b|graphiql|__schema|内省", re.I)),
    ("csrf", re.compile(r"\bcsrf\b|跨站请求伪造", re.I)),
    ("cors", re.compile(r"\bcors\b|跨域", re.I)),
    ("clickjacking", re.compile(r"clickjacking|点击劫持", re.I)),
    ("open-redirect", re.compile(r"open\s*redirect|任意跳转|url\s*跳转", re.I)),
    ("race-condition", re.compile(r"竞态|race\s*condition|并发|条件竞争", re.I)),
    ("business-logic", re.compile(r"业务逻辑|逻辑漏洞|business\s*logic|状态机|支付|优惠券|库存", re.I)),
    ("prototype-pollution", re.compile(r"原型污染|prototype\s*pollution", re.I)),
    ("http-param-pollution", re.compile(r"参数污染|hpp|http\s*parameter\s*pollution", re.I)),
    ("request-smuggling", re.compile(r"请求走私|request\s*smuggling|http\s*desync", re.I)),
    ("deserialization", re.compile(r"反序列化|deserialization|ysoserial", re.I)),
    ("nosql", re.compile(r"\bnosql\b|mongo\s*注入|mongo", re.I)),
    ("type-juggling", re.compile(r"类型混淆|type\s*juggling|弱类型", re.I)),
    ("jndi", re.compile(r"\bjndi\b|log4j|log4shell", re.I)),
    ("el-injection", re.compile(r"\bel\b.*injection|表达式注入|ognl|spel", re.I)),
    ("websocket", re.compile(r"websocket|\bws://|wss://|ws\s*帧", re.I)),
    ("saml", re.compile(r"\bsaml\b", re.I)),
    ("xslt", re.compile(r"\bxslt\b|xslt\s*注入", re.I)),
    ("crlf-injection", re.compile(r"\bcrlf\b|响应拆分|响应头注入", re.I)),
    ("csv-injection", re.compile(r"\bcsv\b.*注入|csv\s*injection", re.I)),
    ("dependency-confusion", re.compile(r"依赖混淆|dependency\s*confusion|供应链", re.I)),
    ("insecure-scm", re.compile(r"\bscm\b|源码管理|git\s*泄露|仓库泄露", re.I)),
    ("web-cache-deception", re.compile(r"web\s*cache\s*deception|缓存欺骗", re.I)),
    ("unauthorized-services", re.compile(r"未授权服务|unauthorized\s*services|匿名\s*redis|匿名\s*mongo", re.I)),
    ("injection-checking", re.compile(r"注入检查|注入点|injection\s*check", re.I)),
    ("api-sec", re.compile(r"\bapi\b.*安全|api\s*sec|接口安全|接口测试", re.I)),
    ("api-recon", re.compile(r"api\s*侦察|接口发现|api\s*recon|抓\s*js|扒\s*js", re.I)),
    ("recon", re.compile(r"信息收集|侦察|recon|子域名|资产测绘|指纹识别", re.I)),
    ("auth-bypass", re.compile(r"认证绕过|auth\s*bypass|登录绕过|任意密码|密码重置", re.I)),
    ("auth-sec", re.compile(r"认证安全|授权|权限|session|会话", re.I)),
]

SCENE_PATTERNS: dict[str, re.Pattern[str]] = {
    "recon": re.compile(r"信息收集|侦察|\brecon\b|子域名|资产|指纹|nmap|httpx|ffuf", re.I),
    "web": re.compile(r"\bweb\b|网页|\bxss\b|\bsqli\b|ssrf|ssti|xxe|命令注入|rce|文件上传|路径穿越|lfi", re.I),
    "api": re.compile(r"\bapi\b|接口|graphql|bola|bfla|mass\s*assignment|jwt|oauth|参数污染|hpp", re.I),
    "auth": re.compile(r"登录|认证|授权|auth|绕过|弱口令|默认口令|验证码|2fa|会话|session|csrf|密码重置", re.I),
    "logic": re.compile(r"越权|idor|竞态|race\s*condition|流程|支付|优惠券|库存|逻辑|批量|业务", re.I),
    "audit": re.compile(r"审计|白盒|静态分析|semgrep|codeql|源码|代码", re.I),
    "crypto": re.compile(r"加密|\bcrypto\b|\brsa\b|\baes\b|\bdes\b|\bhash\b|签名|密钥", re.I),
    "reverse": re.compile(r"逆向|reverse|反汇编|ghidra|\bida\b|调试|二进制|binary", re.I),
    "ir": re.compile(r"应急|incident|取证|forensic|溯源|ioc|恶意样本|malware|木马|后门|backdoor", re.I),
}

SCENE_PRIORITY = ("recon", "web", "auth", "api", "logic", "audit", "ir", "reverse", "crypto")


def _parse_frontmatter(text: str) -> dict[str, str]:
    """解析 SKILL.md 顶部的 YAML frontmatter（只取 name/description）。"""
    data: dict[str, str] = {}
    if not text.startswith("---"):
        return data
    end = text.find("\n---", 3)
    if end == -1:
        return data
    block = text[3:end]
    current = ""
    buf: list[str] = []
    block_markers = {"|", ">", "|-", ">-", "|+", ">+", "|2-", ">2-"}
    for line in block.splitlines():
        if re.match(r"^[A-Za-z_][\w-]*\s*:", line):
            if current:
                data[current] = " ".join(buf).strip().strip("'\"")
            current = line.split(":", 1)[0].strip()
            val = line.split(":", 1)[1].strip()
            buf = [] if (not val or val in block_markers) else [val]
        elif current and line.strip():
            # YAML 折叠块（| / > / >-）的内容行：去掉行首缩进后拼接
            buf.append(line.strip())
    if current:
        data[current] = " ".join(buf).strip().strip("'\"")
    return data


@lru_cache(maxsize=1)
def _scan_skills() -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    if not SKILLS_DIR.exists():
        return out
    for d in sorted(SKILLS_DIR.iterdir()):
        if not d.is_dir() or d.name.startswith("_"):
            continue
        f = d / "SKILL.md"
        if not f.exists():
            continue
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        meta = _parse_frontmatter(text)
        name = meta.get("name") or d.name
        desc = re.sub(r"^[>|][-+]?\s*", "", (meta.get("description") or "").strip())
        if not desc:
            # fallback：取前 160 字符
            body = text.split("---", 2)[-1].strip().replace("\n", " ")
            desc = body[:160]
        out[d.name] = {
            "name": name,
            "description": desc[:400],
            "path": str(f),
            "title": d.name,
        }
    return out


def list_skills() -> list[dict[str, str]]:
    return list(_scan_skills().values())


def skill_names() -> list[str]:
    return sorted(_scan_skills().keys())


def load_skill(name: str, max_chars: int = 14000) -> str:
    """读取一个技能全文（去 frontmatter，截断到 max_chars）。"""
    name = (name or "").strip()
    if not name:
        return ""
    sk = _scan_skills().get(name)
    if not sk:
        # 允许按 name 字段匹配
        for k, v in _scan_skills().items():
            if v.get("name") == name:
                sk = v
                break
    if not sk:
        return ""
    try:
        text = Path(sk["path"]).read_text(encoding="utf-8", errors="replace")
    except Exception:
        return ""
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end != -1:
            text = text[end + 4:].strip()
    if len(text) > max_chars:
        text = text[:max_chars] + f"\n\n...[技能内容截断，原文件 {sk['path']}]"
    return text


def route_skills(text: str, top: int = 4) -> list[str]:
    """根据目标/文本信号选择最相关的技能名。"""
    text = text or ""
    found: list[str] = []
    for skill, pat in DIRECT_SKILL_PATTERNS:
        if pat.search(text) and skill not in found:
            found.append(skill)
    # scene 级兜底
    for scene in SCENE_PRIORITY:
        if SCENE_PATTERNS[scene].search(text):
            for skill in SCENE_SKILLS.get(scene, ()):
                if skill not in found:
                    found.append(skill)
            break
    if not found:
        found.extend(SCENE_SKILLS["general"])
    return found[:top]


def build_skill_context(text: str, top: int = 4, max_chars_per_skill: int = 1200) -> str:
    """生成给 worker 的技能提示块：路由到专项技能，附摘要 + 可按需加载全文。"""
    names = route_skills(text, top=top)
    if not names:
        return ""
    lines = ["# WUMI 5.2 特别版 · 能力路由（系统按目标信号自动匹配，优先参考）"]
    lines.append("可用 load_skill 加载完整技能；search_skills 可模糊查找。先按这些打法验证，再回到证据。")
    for n in names:
        sk = _scan_skills().get(n)
        if not sk:
            continue
        body = load_skill(n, max_chars=max_chars_per_skill)
        if not body:
            continue
        lines.append(f"\n## [{n}] {sk.get('description','')[:180]}")
        lines.append(body[:max_chars_per_skill])
    return "\n".join(lines) + "\n\n"


def catalog(count: int = 12) -> str:
    """紧凑技能目录，用于 system prompt 占位。"""
    sk = list_skills()
    return ", ".join(f"{s['title']}" for s in sk[:count]) + (" ..." if len(sk) > count else "")


def search_skills(query: str, limit: int = 8) -> list[dict[str, str]]:
    q = (query or "").strip().lower()
    if not q:
        return list_skills()[:limit]
    hits = []
    for s in list_skills():
        hay = f"{s['name']} {s['description']}".lower()
        if q in hay or any(tok and tok in hay for tok in q.split()):
            hits.append(s)
    return hits[:limit]
