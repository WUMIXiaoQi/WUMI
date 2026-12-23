"""WUMI 特别版作战 doctrine —— 把我们的实战理解写进系统。

适用于 EduSRC 与 企业SRC 双模式，不包含任何私人信息、账号或密钥。
内容来源：长期实战中沉淀的验收口径、挖掘纪律、报告规范、生产红线与反溯源原则。
"""
from __future__ import annotations

import json
import re
from typing import Any

from app.wumi import compliance as wumi_compliance

DOCTRINE_VERSION = "5.2-special"

# 固定铁律：存储型 XSS / 上传 / 可写字段验证文本只能且必须是这一句。
XSS_FIXED_TEXT = "杂鱼～被wu进来了叭ざこ～mi可真是杂鱼呢～ EDUSRC莫言留（此条仅为测试文本证明漏洞存在）"

_ENTERPRISE_ALIASES = {"enterprise", "corp", "company", "企业", "企业src", "企业SRC"}


def normalize_mode(src_type: str | bool | None) -> str:
    if isinstance(src_type, bool):
        return "enterprise" if src_type else "edusrc"
    value = str(src_type or "edusrc").strip().lower()
    return "enterprise" if value in _ENTERPRISE_ALIASES else "edusrc"


# ---------------------------------------------------------------------------
# 结构化规矩（API / UI / prompt 共用）
# ---------------------------------------------------------------------------

COMMON_RULES: list[dict[str, Any]] = [
    {
        "id": "truth",
        "title": "漏洞 = 已证明的真实影响",
        "items": [
            "接口存在、配置看着危险、扫描器结果、版本匹配、理论可能，都不是漏洞。",
            "每个发现追问一句「然后呢？攻击者实际拿到/改掉了什么？」——拿不出实锤就不提交。",
            "证据必须来自同一次真实请求与响应，raw_request / raw_response 自洽；长响应保留关键头尾和少量样本表。",
            "不臆想、不编造成功：200/空响应/错误码/success 文案/错误码语义猜测都不算成功。",
        ],
    },
    {
        "id": "verify",
        "title": "验证到位与基线对比",
        "items": [
            "先基线后变体：注入类先测正常请求、单引号、闭合/正常化三点；正常请求也 500 说明可能是应用自身 bug，不是注入。",
            "写/删/改必须用真实对象 ID，且通过详情/列表/登录等旁路做 before → after 回读；只贴写接口 200/success 或 data:0 不算。",
            "任意文件读取要读到配置/日志里的敏感信息；文件上传要证明能解析执行（getshell），或 HTML/SVG 上传到目标同域且访问 Content-Type=text/html（存储型 XSS）。",
            "认证绕过/参数篡改要实际进入目标账号（拿到 Set-Cookie/登录后页面），不能只凭跳转或接口名推断。",
            "链式思维：信息泄露 → 凭证/密钥 → 越权 → 敏感操作；拿到一个点要问下一步能打开什么。",
        ],
    },
    {
        "id": "half_finished",
        "title": "半成品与误报清单（不提交，除非已完成验证）",
        "items": [
            "secret/API Key/前端硬编码签名密钥：只发现不算，必须伪造签名/调通接口/越权/盗刷并贴证据。",
            "CORS 宽松：只配置宽松不算，必须配合具体敏感接口实证跨域窃取到真实数据。",
            "无验证码/可批量注册：单独不算，必须登录后测到越权/受限数据/管理功能等下游危害。",
            "第三方地图/云 API Key 泄露：只验证有效不算，必须证明实际盗刷/越权/损失。",
            "图形/算术验证码明文回显：只破自动化，不算；短信/手机 OTP 回显并能登录/改密/接管才算。",
            "Swagger/Actuator/Druid/Nacos/接口文档/默认配置/初始化密码：只看到页面不算，要提取可用凭证/配置/数据或拿到操作能力。",
            "文件上传只传 txt/图片、文件查看只能看普通文件：不够格，除非能解析执行或命中敏感数据。",
            "弱口令登录成功但只看到菜单/空后台/接口文档：不算，必须证明登录后的实际数据/操作危害。",
            "密码修改不需要旧密码但需要短信/邮箱验证码 = 正常第二因素，不是漏洞；必须能独立完成绕过/任意用户接管。",
            "CAS/统一认证 logout 的 service/redirect 纯开放跳转：不交，除非同一报告打通 ticket/token/session 泄露、SSO 绕过或受限业务影响。",
            "泄露凭证、用户提供的账号密码/Cookie/Token 登录成功只是入场券，不是漏洞；必须登录后拿受限数据/越权/敏感写操作/getshell。",
            "公开接口先排除：首页/小程序/官网正常公开调用的公告/介绍/列表/预约等展示数据，不是未授权也不是信息泄露。",
        ],
    },
    {
        "id": "backdoor",
        "title": "疑似被黑/后门服务器（高危，别判 no_vuln）",
        "items": [
            "页面被篡改为赌博/色情/彩票/垃圾内容、被注入暗链、发现 webshell → 服务器完整性已被破坏。",
            "vuln_type=backdoor_compromised，定级高危~严重；即使入侵手法不明确也要提交，不要判 no_vuln。",
        ],
    },
]

EDUSRC_RULES: list[dict[str, Any]] = [
    {
        "id": "scope",
        "title": "EduSRC 范围与评分",
        "items": [
            "范围：教育部/人社部/中科院及所属、各级教育厅/教育局/人社局、各级学校与技校、教育相关软件。",
            "严重 9-10：RCE/getshell/上传 webshell/核心库注入/大量身份证等核心数据。",
            "高危 7-9：普通系统权限/普通 SQL 注入/批量够格数据/认证绕过进后台/后台弱口令（看登录后实际危害）。",
            "中危 4-7：水平越权/任意文件操作/业务逻辑缺陷/短信 OTP 导致登录改密/条件注入。",
            "低危 0-4：影响有限、需用户交互的漏洞；中危以下谨慎投入。",
        ],
    },
    {
        "id": "strict_sensitive",
        "title": "敏感信息四类标准",
        "items": [
            "只认四种：① 身份证照片 ② 大头照/人脸照片 ③ 身份证号码 ④ 密码哈希（口令散列/明文口令）。",
            "姓名、手机号、邮箱、地址、订单、校区、设备信息、价格、管理员账号名、运行状态、统计/公开展示数据一律不算「敏感信息泄露」。",
            "命中四类后仍要贴出真实样本/响应证据，不能只写关键词。",
        ],
    },
    {
        "id": "unauthorized_threshold",
        "title": "未授权访问「三选一」门槛",
        "items": [
            "接口没鉴权本身不是可收漏洞，必须先排除公开接口，再突破拿到以下之一：",
            "① 四类死规矩敏感数据；",
            "② 可用凭证或拿下系统（可登录账密、可用 token/session、getshell、heapdump 提取可用 DB 密码）；",
            "③ 未授权敏感写操作（改/删他人数据、改配置、资金/业务变更）并有实证。",
            "普通业务数据/反馈/招标/设备/订单/统计、只能看文件没拿到敏感数据、上传 txt 没 getshell 都不够格。",
        ],
    },
    {
        "id": "xss_rule",
        "title": "XSS 规则（只收存储型）",
        "items": [
            "反射型 XSS / Self-XSS 一律不报、不浪费时间；只收能持久化落库并在他人访问时触发的存储型。",
            f"所有 XSS 验证、上传、写入目标的可写字段文本，只能且必须原样使用固定句子：{XSS_FIXED_TEXT}",
            "落库结果/弹窗/截图里要能看到这句；上传 HTML/SVG 到目标站同域且以 text/html 访问也按存储型处理。",
        ],
    },
    {
        "id": "edu_roi",
        "title": "实战优先级（ROI 从高到低）",
        "items": [
            "① 认证绕过/越权/未授权访问（最高 ROI）→ ② 注入类（SQL/NoSQL/SSTI/RCE）→ ③ 文件上传 getshell → ④ 信息泄露→链式利用 → ⑤ 业务逻辑 → ⑥ 弱口令（小字典，不中立刻放弃）。",
            "低价值动作禁止：长 sleep、全端口 nmap、无模板 nuclei 泛扫、无参数 sqlmap 泛扫、大字典目录爆破、中后期打姊妹域。",
            "快速收敛：目标不可达、纯静态空壳无交互、WAF 完全拦住无法绕过、3-5 个动作确认无攻击面。",
        ],
    },
    {
        "id": "edu_report",
        "title": "EduSRC 报告与提交要求",
        "items": [
            "标题只填单位名称（高校/教育局等），不写「XX 存在 XX 漏洞」，公开标题不暴露具体系统名；中小学/中职/未单独收录学校写主管教育局。",
            "必含：漏洞描述+危害、涉及 URL、验证所需账号密码（如有）、完整利用过程数据包、清晰利用证明截图；非 edu.cn 附归属证明截图。",
            "同单位同系统多漏洞打包成一份提交；同单位不同系统同类漏洞分开；多个弱漏洞合并成系统性缺陷报告，别拆成低危碎片。",
            "报告只保存到本地安全评估目录，是否提交由用户决定，不自动提交任何平台。",
        ],
    },
]

ENTERPRISE_RULES: list[dict[str, Any]] = [
    {
        "id": "ent_scope",
        "title": "企业 SRC 范围与高价值影响",
        "items": [
            "只打授权范围内的企业资产；worker 不跨目标去扫姊妹域或关联公司，资产扩展交给搜集阶段。",
            "高价值：RCE/getshell/命令执行/任意文件读写/反序列化/SSTI；核心库注入；云/CI/CD/运维接管；管理员权限；任意用户接管；关键业务写操作。",
            "高价值数据：客户/员工/订单/合同/发票/供应商/工单/审批/财务流水/内部配置等受限数据；可用账号/token/session/JWT/API Key/云凭证/DB 密码/密码哈希。",
            "高价值逻辑：SSO/OAuth/JWT/会话、多租户隔离、BOLA/BFLA/IDOR、越权导出、订单/退款/优惠券/审批状态机、上传解析/导入导出、业务并发。",
            "定级：严重 9-10 服务器/核心库/云与 CI 接管；高危 7-9 管理员/批量受限数据/任意用户接管/关键写操作；中危 4-7 局部越权/有限业务影响；低危 0-4 低敏信息与强前置条件。",
        ],
    },
    {
        "id": "ent_redlines",
        "title": "企业生产资产红线（硬性，违反即事故）",
        "items": [
            "禁止任何写/改/删数据：不 INSERT/UPDATE/DELETE/DROP/TRUNCATE，不调用增删改接口。",
            "禁止改密/重置任何账号密码（含 admin/DB 密码）；拿到只读不动。",
            "禁止批量下单/退款/转账/发短信/邮件/导入导出全表；IDOR/越权只读少量样本并脱敏。",
            "禁止 DoS/压测/大字典爆破/全端口宽扫；弱口令只做少量高命中组合。",
            "禁止 sqlmap --dump/--dump-all/--os-shell/--file-write/--sql-shell；SQLi 用布尔/延时/单条读取证明。",
            "禁止上传真实 webshell/落持久后门/定时任务/开机自启；上传仅用无害探针证明可解析。",
            "禁止删除/覆盖文件与配置；拿到证据即停，绝不实际造成数据、业务或服务损害。",
        ],
    },
    {
        "id": "ent_evidence",
        "title": "企业证据与报告规范",
        "items": [
            "raw_request/raw_response 必须同一次真实请求；状态变化必须有旁路 before → after 或等价回读证据。",
            "owner 写企业/集团/业务系统归属 + 确认依据（域名、备案/证书 CN、页面版权、FOFA org、登录页品牌等）。",
            "poc 用 curl 或可执行命令一键可复现；kill_chain 按真实顺序记录侦察→定位→利用→取证；写清影响范围与修复建议。",
            "响应很长时保留关键头尾与 3-5 条脱敏样本表，并标注总量；不要贴全量敏感数据。",
            "只发现 key/secret/CORS/Swagger/公开接口/版本号/内网 IP/路径/接口文档/默认配置/空后台 → 不收，要么继续打穿，要么 finish.deepen_lead 交棒。",
        ],
    },
]

OPSEC_RULES: list[dict[str, Any]] = [
    {
        "id": "opsec",
        "title": "反溯源与操作安全",
        "items": [
            "被动查询（FOFA/证书日志/搜索引擎/Wayback）发生在平台侧，不碰目标，可直连。",
            "主动探测/发包（curl、nuclei、Burp、浏览器访问、上传/注入验证）建议走不绑定真实身份的代理/VPS 出口。",
            "本平台统一出口：设置环境变量 WUMI_ACTIVE_PROXY=socks5h://host:port 或 http://host:port，worker http_request / recon / JS 抓取 / run_shell 会统一走代理。",
            "实名云服务器（如绑了域名/备案的 ECS）不能作为主动打外网的出口，避免 HIDS 告警与溯源。",
            "payload、测试文本、文件名、截图里不留真实身份信息；固定 XSS 测试文本只是统一标记，不算实名。",
            "只在授权范围测试；最小化验证、拿证据就停、不拖库、不留 shell、不破坏、不碰真实用户数据。",
        ],
    }
]


# ---------------------------------------------------------------------------
# 提示词块（注入 worker / reviewer / report assistant）
# ---------------------------------------------------------------------------

_COMMON_WORKER = f"""# 作业规则（最高优先级；与上文冲突时以本条为准）
- 漏洞 = 已证明真实影响。接口存在/配置看着危险/扫描器结果/理论可能都不算；每个发现追问「然后呢？实际拿到/改了什么？」
- 证据必须同一次真实请求+响应自洽；raw_request/raw_response 可复现，poc 一键可用，kill_chain 按真实顺序，owner 带归属依据。
- 先基线后变体：注入先测正常请求、单引号、闭合三点；正常请求也 500 可能是应用 bug，不是注入。
- 写/删/改必须用真实对象 ID，并用详情/列表/登录等旁路做 before → after 回读；只贴写接口 200/success 或 data:0 不算。
- 密码修改不需要旧密码但要短信/邮箱验证码 = 正常第二因素，不是漏洞；必须能独立完成绕过/任意用户接管。
- 公开接口先排除（首页/小程序/官网正常调用的公告/列表/展示数据）；泄露凭证/用户账密登录成功只是入场券，必须登录后拿受限数据/越权/敏感写操作/getshell。
- 半成品不交：secret/key 未利用、CORS 宽松未窃取数据、无验证码注册无下游、第三方 key 未盗刷、图形验证码回显、Swagger/Actuator/默认配置仅页面、上传 txt/图片未执行、文件查看普通文件、弱口令空后台、CAS logout 纯跳转、短信模板未配置。
- 上传：证明可解析执行 getshell；或 HTML/SVG 上传到目标同域且访问 Content-Type=text/html（存储型 XSS）；第三方对象存储/强制下载不算。
- 图形/算术验证码明文回显不算；短信/手机 OTP 回显并能登录/改密才算。
- 疑似被黑/暗链/赌博页面/webshell → vuln_type=backdoor_compromised，高危~严重，别判 no_vuln。
- 反溯源：被动测绘可直连；主动发包若配置 WUMI_ACTIVE_PROXY 会自动走代理；payload/文件名/测试文本不留真实身份，最小化请求，拿证据即停，不拖库、不留 shell、不破坏。
- 提交前先调用 acceptance_check 本地验收器；有 blockers 就继续补齐或 finish.deepen_lead，不要把半成品丢给 reviewer。"""

_EDU_WORKER = f"""# EduSRC 铁律（必须遵守）
- 敏感信息泄露只认四类：①身份证照片 ②大头照/人脸照片 ③身份证号码 ④密码哈希/明文口令。姓名/手机号/邮箱/地址/订单/设备/统计/公开数据一律不算。
- 未授权访问三选一门槛：突破后拿到死规矩敏感数据、可用凭证/拿下系统/可用 DB 密码/getshell、或未授权敏感写操作实证；接口没鉴权本身不收。
- XSS 只收存储型，反射型一律不报不浪费时间；所有 XSS/上传/可写字段验证文本只能原样使用固定句子：{XSS_FIXED_TEXT}
- ROI 顺序：认证绕过/越权/未授权 > 注入 > 上传 getshell > 信息泄露链式 > 业务逻辑 > 弱口令；低价值 3-5 动作收敛。
- 标题只写单位全称，不写系统名/漏洞名；同单位同系统多洞打包；非 edu.cn 附归属证明。"""

_ENTERPRISE_WORKER = """# 企业SRC 口径与生产红线（必须遵守）
- 高价值影响：RCE/getshell/任意文件读写/反序列化/SSTI、核心库注入、云/CI/CD/运维接管、管理员权限、任意用户接管、关键业务写操作；客户/员工/订单/合同/发票/供应商/工单/审批/财务/内部配置等受限数据；可用账号/token/session/JWT/API Key/云凭证/DB 密码/密码哈希；SSO/OAuth/JWT/多租户/BOLA/BFLA/IDOR/业务逻辑。
- 生产红线（硬）：禁止写/改/删任何数据（INSERT/UPDATE/DELETE/DROP/TRUNCATE）；禁止改/重置任何密码；禁止批量下单/退款/转账/发短信邮件/导出全表；禁止 DoS/压测/大字典/全端口；禁止 sqlmap --dump/--os-shell/--file-write/--sql-shell；禁止上传真实 webshell/持久后门；越权/数据泄露只取少量脱敏样本，证明危害即停。
- 企业报告：owner 写企业/系统归属+依据（域名/备案/证书/页脚/org/品牌）；同次真实 raw 包；状态变化需旁路回读；poc 一键复现；kill_chain 真实；写清业务影响、影响范围与修复建议。
- 半成品不收：只发现 secret/key/CORS/Swagger/公开接口/版本号/内网 IP/路径/接口文档/默认配置/空后台；差一步用 deepen_lead 交棒。"""


def worker_block(src_type: str | bool | None) -> str:
    mode = normalize_mode(src_type)
    base = _COMMON_WORKER + "\n\n" + (_ENTERPRISE_WORKER if mode == "enterprise" else _EDU_WORKER)
    if mode == "enterprise":
        # 企业模式：固化项目侧 AI 辅助安全测试约束（ByteSRC Harness v1）
        base = base + "\n\n" + wumi_compliance.worker_prompt_block()
    return base


def reviewer_block(src_type: str | bool | None) -> str:
    mode = normalize_mode(src_type)
    if mode == "enterprise":
        return """# 我们的理解 · 企业复核补充
- 对照企业高价值影响：受限数据/可用凭证/token/云与 DB 密钥/管理员权限/任意用户接管/关键业务写操作/RCE 或 getshell；只有版本号、内网 IP、路径、phpinfo、公开数据、接口文档、默认配置、空后台、200/success 文案不算。
- 企业生产红线：若证据/poc 显示破坏性写删改、改密、批量导出、DoS/爆破、落 webshell、sqlmap dump/os-shell 等，直接 ignored 或打回，不得 accepted。
- 写接口必须有旁路回读 before→after；登录成功/仅进个人中心不是洞，必须同报告实证受限数据/越权/写操作/业务系统危害。
- 只发现 secret/API key/CORS/无验证码注册但没打通下游危害 → 线索真实且下一步具体才 deepen，否则 ignored。
- 报告字段核对：owner 归属依据、同次 raw 请求响应、可复现 poc、kill_chain、影响范围/业务影响；缺失关键证据不得 accepted。""" + "\n\n" + wumi_compliance.reviewer_prompt_block()
    return f"""# 我们的理解 · EduSRC 复核补充
- 敏感信息死规矩只认四类（身份证照片/大头照人脸照片/身份证号码/密码哈希或明文口令）；其它普通 PII 一律不算敏感信息泄露。
- 未授权访问三选一门槛：死规矩敏感数据、可用凭证/拿下系统/getshell/DB 密码、或未授权敏感写操作实证；接口没鉴权/公开接口不算。
- XSS 只收存储型，反射型/Self-XSS 一律 ignored；存储型验证文本应为固定句子（缺失时可 deepen 要求补证并统一文本）：{XSS_FIXED_TEXT}
- 图形验证码回显 ignored；短信 OTP 回显能登录/改密才收；上传只在 txt/图片不算，需 getshell 或同域 HTML/SVG 存储型；secret/CORS/第三方 key/无验证码注册/默认配置/Swagger/弱口令空后台未打穿 → deepen 或 ignored；CAS logout 纯跳转 ignored。
- 写操作必须真实对象 + 旁路回读；密码重置必须证明状态变化/新密码可登录；只贴 200/success/错误码不算。
- 标题只写单位名称（不写漏洞名/系统名）；同单位同系统多洞应打包；报告需含 URL、账号（如有）、完整数据包、利用证明说明、非 edu.cn 归属证明。"""


def report_assistant_block(src_type: str | bool | None) -> str:
    mode = normalize_mode(src_type)
    base = f"""# 报告助手规则（{('企业SRC' if mode == 'enterprise' else 'EduSRC')}）
- 你只围绕当前报告工作；结论先行，先回答真实性/危害/证据链是否达标，再给出具体要补的请求、响应、样本或复现动作。
- 绝不编造成功：上下文没有的响应/状态变化不能推测为已成功；返回 200/错误码/空响应/含糊文案必须判为未打穿。
- 提醒同次真实请求响应自洽、poc 一键复现、kill_chain 真实、owner 带归属依据；写/删/改必须有旁路 before→after 回读；密码重置需状态变化或新密码可登录。
- 发现半成品（secret/key 未利用、CORS 未窃取、无验证码注册无下游、第三方 key 未盗刷、图形验证码回显、上传 txt、Swagger/默认配置仅页面、弱口令空后台、CAS logout 纯跳转、凭证登录成功只是入场券）要明确判不够格并给出打穿路径。
- 默认只基于上下文回答；仅在用户明确要求复测时才做少量定向请求，禁止扫描/批量/改密/改数据/破坏现场。"""
    if mode == "enterprise":
        return base + """
- 企业口径：核对高价值业务影响（RCE/getshell、核心库注入、受限业务数据、可用凭证/token/云或 DB 密钥、管理员/任意用户接管、关键业务写操作）；核对生产红线（是否出现破坏性写删改、改密、批量导出、DoS、落 webshell 等）。
- 企业报告必含：归属单位/系统+依据、影响范围、复现步骤、PoC、原始请求响应、攻击链路、脱敏数据样本、修复建议。""" + "\n\n" + wumi_compliance.report_prompt_block()
    return base + f"""
- EduSRC 口径：敏感信息只认四类（身份证照片/大头照人脸/身份证号/密码哈希或明文口令）；未授权访问必须达到三选一门槛；XSS 只收存储型，验证文本固定为：{XSS_FIXED_TEXT}
- EduSRC 报告：标题只写单位名称（不写系统名/漏洞名），必含描述+危害、URL、验证账号（如有）、完整数据包、利用证明截图说明、非 edu.cn 归属证明；同单位同系统多洞建议打包，多个弱漏洞打包成系统性缺陷。"""


# ---------------------------------------------------------------------------
# 本地验收器
# ---------------------------------------------------------------------------

_STRICT_SENSITIVE_PATTERNS = (
    r"身份证(?:号|号码|照片|图片|正反面|扫描)?", r"证件号", r"大头照", r"人脸照片", r"人脸",
    r"密码哈希", r"口令哈希", r"password\s*hash", r"明文口令", r"明文密码",
    r"\bhash\b", r"bcrypt", r"argon2", r"pbkdf2", r"密码散列", r"口令散列",
)
_CREDENTIAL_SIGNAL_PATTERNS = (
    r"可用\s*(?:凭证|账号|密码|token|session|jwt)", r"set-cookie", r"登录成功", r"登录进",
    r"getshell", r"webshell", r"解析执行", r"命令执行", r"rce", r"db\s*密码", r"数据库密码",
    r"heapdump", r"token", r"session", r"jwt", r"api\s*key", r"access[_-]?key", r"云密钥",
    r"越权", r"idor", r"bola", r"bfla",
)
_WRITE_MARKERS = (
    "updatedel", "delete", "remove", "update", "modify", "edit", "save", "insert", "create",
    "删除", "删", "修改", "更新", "写操作", "改配置", "改密码", "重置密码",
)
_ZERO_EFFECT_PATTERNS = (
    r'"data"\s*:\s*0\b', r'"affected(?:rows)?"\s*:\s*0\b', r'"row(?:s|count)?"\s*:\s*0\b',
    r'"count"\s*:\s*0\b', r"\b0\s+rows?\b", r"影响\s*0", r"0\s*行",
)
_READBACK_PATTERNS = (
    r"再次查询", r"回读", r"before", r"after", r"前后对比", r"状态变化", r"修改前", r"修改后",
    r"删除后查询", r"已删除", r"已更新", r"修改后查询", r"新密码.*登录", r"登录成功",
)
_UTILIZATION_PATTERNS = (
    r"伪造签名", r"调通", r"调用成功", r"越权", r"盗刷", r"损失", r"窃取", r"拿到.*数据",
    r"读取.*数据", r"登录成功", r"可用\s*(?:token|session|key|凭证)", r"造成实际",
)
_ENTERPRISE_HIGH_VALUE_PATTERNS = (
    r"rce", r"getshell", r"webshell", r"命令执行", r"代码执行", r"反序列化", r"ssti",
    r"任意文件(?:读|写|下载|上传|删除)", r"sql\s*注入", r"nosql", r"注入.*(?:数据|库)",
    r"未授权", r"越权", r"idor", r"bola", r"bfla", r"管理员", r"后台", r"任意用户",
    r"账号|token|session|jwt|api[\s_-]*key|云凭证|云密钥|db\s*密码|数据库密码|密码哈希",
    r"客户|员工|订单|合同|发票|供应商|工单|审批|财务|内部配置|业务数据|敏感数据|受限数据",
    r"写操作|状态变化|改配置|权限", r"多租户|sso|oauth",
)
_ENTERPRISE_DESTRUCTIVE_PATTERNS = (
    (r"\bsqlmap\b[^\n]*(?:--dump(?:-all)?|--os-shell|--file-write|--sql-shell)", "禁止 sqlmap dump/os-shell/file-write/sql-shell"),
    (r"\b(?:drop|truncate)\s+(?:table|database)\b", "禁止 DROP/TRUNCATE 生产库"),
    (r"\bdelete\s+from\b", "禁止 DELETE FROM 生产数据"),
    (r"\b(?:insert\s+into|update\s+\w+\s+set)\b", "禁止 INSERT/UPDATE 写生产数据"),
    (r"\b(?:alter\s+user|set\s+password|update\s+[^\n]*password\s*=)", "禁止修改/重置密码"),
    (r"\bpasswd\s+\w+", "禁止 passwd 改密"),
    (r"(?:weevely|antsword|behinder|冰蝎|哥斯拉|godzilla)", "禁止 webshell 管理工具/持久后门"),
    (r"\b(?:hydra|medusa)\b", "禁止大规模爆破工具"),
    (r"\b(?:ab|wrk|siege)\s+-", "禁止压测/DoS 工具"),
    (r"-w\s+\S*(?:rockyou|big\.txt|10k|100k|million)", "禁止超大字典爆破"),
    (r"\b(?:crontab|systemctl\s+enable|nohup)\b[^\n]*(?:curl|wget|bash|sh\s)", "禁止植入定时任务/开机自启后门"),
)
_URL_MARKERS = r"https?://"


def _as_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, dict):
        parts = []
        for k, v in value.items():
            parts.append(f"{k}: {_as_text(v)}")
        return "\n".join(parts)
    if isinstance(value, (list, tuple)):
        return "\n".join(_as_text(v) for v in value)
    if isinstance(value, (str, int, float, bool)):
        return str(value)
    return json.dumps(value, ensure_ascii=False, default=str)


def _contains_any(text: str, patterns: tuple[str, ...]) -> bool:
    return any(re.search(pat, text, re.I) for pat in patterns)


def _finding_text(data: dict[str, Any]) -> str:
    fields = (
        "vuln_type", "title", "target_url", "owner", "description", "steps", "poc",
        "raw_request", "raw_response", "affected_scope", "evidence", "kill_chain", "self_check",
    )
    return "\n".join(_as_text(data.get(f)) for f in fields)


def acceptance_check(data: dict[str, Any], src_type: str | bool | None = "edusrc") -> dict[str, Any]:
    """按当前 SRC 模式对 Finding 做确定性提交前自检。

    返回 {ok, mode, blockers, warnings, checks, next_steps, fixed_xss_text}。
    这不是漏洞鉴定器，而是把我们的硬口径/半成品清单/生产红线变成可执行门禁。
    """
    if isinstance(data, dict) and isinstance(data.get("finding"), dict):
        src_type = data.get("src_type") or src_type
        data = data["finding"]
    if not isinstance(data, dict):
        return {
            "ok": False, "mode": normalize_mode(src_type),
            "blockers": ["输入不是有效的 Finding 对象"], "warnings": [], "checks": [],
            "next_steps": ["传完整的 finding 字段"], "fixed_xss_text": XSS_FIXED_TEXT,
            "doctrine_version": DOCTRINE_VERSION,
        }
    mode = normalize_mode(src_type)
    blob = _finding_text(data)
    low = blob.lower()
    vuln_type = str(data.get("vuln_type") or "").lower()
    title = str(data.get("title") or "")
    desc = str(data.get("description") or "")
    head = f"{vuln_type}\n{title}\n{desc}".lower()
    self_check = data.get("self_check") if isinstance(data.get("self_check"), dict) else {}

    checks: list[dict[str, Any]] = []
    blockers: list[str] = []
    warnings: list[str] = []
    next_steps: list[str] = []

    def check(cid: str, passed: bool, message: str, *, level: str = "blocker", next_step: str = "") -> bool:
        checks.append({"id": cid, "passed": bool(passed), "level": "ok" if passed else level, "message": message})
        if passed:
            return True
        if level == "blocker":
            blockers.append(message)
        else:
            warnings.append(message)
        if next_step and next_step not in next_steps:
            next_steps.append(next_step)
        return False

    # ---- 基础证据包 ----
    raw_req = str(data.get("raw_request") or "").strip()
    raw_resp = str(data.get("raw_response") or "").strip()
    ev_text = _as_text(data.get("evidence"))
    has_req = bool(raw_req) or bool(re.search(r"curl\s+", ev_text, re.I))
    has_resp = bool(raw_resp) or bool(re.search(r"HTTP/\d|status[^\n]*\d{3}|响应|response", ev_text, re.I))
    check(
        "evidence_pair", has_req and has_resp,
        "缺少同一次真实请求/响应取证包（raw_request + raw_response）" if not (has_req and has_resp)
        else "取证包包含请求与响应结构",
        next_step="用 http_request 重放一次最小验证请求，把同次 raw_request/raw_response 贴进 Finding",
    )
    poc_text = str(data.get("poc") or "").strip()
    check(
        "poc", bool(poc_text),
        "缺少可复现 PoC（curl 命令或可执行步骤）" if not poc_text else "PoC 存在",
        level="blocker", next_step="补一条可一键复现的 curl/PoC，不得含不可回滚的破坏性操作",
    )
    target_url = str(data.get("target_url") or "").strip()
    check(
        "target_url", bool(re.search(_URL_MARKERS, target_url) or target_url),
        "缺少 target_url" if not target_url else "target_url 存在",
        next_step="填写漏洞所在精确 URL",
    )
    owner = str(data.get("owner") or "").strip()
    check(
        "owner", bool(owner),
        "owner 未填写（应写归属单位/系统全称 + 确认依据）" if not owner else "owner 已填写",
        level="warning", next_step="按域名/备案/证书/页脚/FOFA org 核实归属并写进 owner",
    )
    steps = data.get("steps")
    steps_ok = isinstance(steps, list) and len([s for s in steps if str(s).strip()]) >= 1
    check(
        "steps", steps_ok,
        "复现步骤缺失或为空" if not steps_ok else "复现步骤存在",
        level="warning", next_step="逐条写清复现步骤（正常请求/变体/差异/证据）",
    )
    chain = data.get("kill_chain")
    check(
        "kill_chain", isinstance(chain, list) and len(chain) >= 1,
        "kill_chain 为空（侦察→定位→利用→取证链路未记录）" if not (isinstance(chain, list) and chain) else "kill_chain 存在",
        level="warning", next_step="补全按真实时间顺序的攻击链路",
    )

    # ---- self_check 硬性排除 ----
    if self_check.get("needs_admin_login"):
        check("self_check_admin", False, "需要管理员后台登录才能触发，属于不收类型",
              next_step="寻找无需后台权限即可实证的入口，或直接放弃该线索")
    if self_check.get("needs_mitm"):
        check("self_check_mitm", False, "需要中间人攻击，属于不收类型",
              next_step="放弃 MITM 依赖型线索")
    if self_check.get("scanner_only_no_poc"):
        check("self_check_scanner", False, "仅扫描器输出且无可用 PoC，属于不收类型",
              next_step="回到 http_request 构造最小可复现请求，拿不到就放弃")
    if self_check.get("is_public_interface"):
        check("self_check_public", False, "该接口本就是面向公众的公开接口，访问它不构成漏洞",
              next_step="先排除公开接口；只有证明受限资源访问或敏感写操作才算")
    if self_check.get("is_reflected_xss"):
        check(
            "self_check_reflected_xss", mode == "enterprise",
            "反射型 XSS：EduSRC 一律不收，只收存储型" if mode == "edusrc"
            else "反射型/Self-XSS 价值低，企业模式需更强业务影响证据",
            level="blocker" if mode == "edusrc" else "warning",
            next_step="EduSRC 放弃反射型 XSS；只验证可落库并在他人访问时触发的存储型",
        )
    if self_check.get("is_pure_info_leak"):
        hits_strict = _contains_any(blob, _STRICT_SENSITIVE_PATTERNS)
        if mode == "edusrc" and not (self_check.get("info_leak_hits_strict_list") and hits_strict):
            check("self_check_info_leak", False,
                  "EduSRC 敏感信息只认四类（身份证照片/大头照人脸/身份证号/密码哈希或明文口令），当前证据未命中",
                  next_step="转向四类死规矩数据或未授权三选一门槛；普通 PII/业务数据不要交")
        elif mode == "enterprise" and not _contains_any(low, _ENTERPRISE_HIGH_VALUE_PATTERNS):
            check("self_check_info_leak", False, "企业模式信息泄露未体现受限业务数据或可利用价值",
                  level="warning", next_step="证明泄露的是本应受限的企业数据并能带来业务影响")
        else:
            check("self_check_info_leak", True, "信息泄露已声明命中高价值敏感口径")

    # ---- 敏感信息死规矩（EduSRC） ----
    info_leak_case = bool(re.search(r"info|leak|disclosure|sensitive|敏感信息|信息泄露|数据泄露", head))
    if mode == "edusrc" and info_leak_case:
        strict_hits = _contains_any(blob, _STRICT_SENSITIVE_PATTERNS)
        check(
            "edu_strict_sensitive", strict_hits,
            "EduSRC 敏感信息泄露未命中四类死规矩（身份证照片/大头照人脸照片/身份证号码/密码哈希或明文口令）",
            next_step="只有拿到四类数据才算敏感信息泄露；否则改走越权/未授权三选一或放弃",
        )

    # ---- 未授权 / 越权门槛 ----
    unauth_case = bool(re.search(r"unauthor|idor|access[_\s-]?control|bola|bfla|越权|未授权|权限绕过", head))
    if unauth_case:
        threshold_hit = (
            _contains_any(blob, _STRICT_SENSITIVE_PATTERNS)
            or _contains_any(blob, _CREDENTIAL_SIGNAL_PATTERNS)
            or (any(m in low for m in _WRITE_MARKERS) and _contains_any(low, _READBACK_PATTERNS))
        )
        if mode == "edusrc":
            check(
                "edu_unauth_threshold", threshold_hit,
                "未授权/越权未达到 EduSRC 三选一门槛（死规矩敏感数据 / 可用凭证或拿下系统 / 敏感写操作实证）",
                next_step="继续打穿：拿四类敏感数据、可用凭证/系统权限，或做可回读的敏感写操作；打不穿就写 deepen_lead",
            )
        else:
            check(
                "ent_unauth_threshold", threshold_hit,
                "企业未授权/越权未体现受限数据、可用凭证/权限或可回读的敏感写操作",
                next_step="补证越权对象属于他人/受限资源，并给出样本或写入前后回读；打不穿就写 deepen_lead",
            )

    # ---- 写操作效果 ----
    write_markers = any(m in low for m in _WRITE_MARKERS)
    if write_markers:
        zero_hit = any(re.search(p, low, re.I) for p in _ZERO_EFFECT_PATTERNS)
        readback_hit = _contains_any(low, _READBACK_PATTERNS)
        check(
            "write_readback", (not zero_hit) and readback_hit,
            "写/删/改接口缺少真实对象与旁路回读（before→after）；data:0/affectedRows:0/仅 200/success 不算" if not ((not zero_hit) and readback_hit) else "写操作具备回读证据",
            next_step="找真实对象 ID，执行最小可逆写操作后用详情/列表/登录旁路回读证明状态真的变了；不能证明就 finish(no_vuln)+deepen_lead",
        )

    # ---- 凭证登录只是入场券 ----
    login_ticket_case = bool(re.search(r"weak[_\s-]?pass|weak_password|默认口令|弱口令|泄露凭证|凭证登录|cas|sso|统一认证|个人中心|castgc", head))
    follow_through = _contains_any(low, (
        _STRICT_SENSITIVE_PATTERNS + (
            r"受限数据", r"他人数据", r"越权", r"管理员", r"后台.*(?:数据|管理|配置)",
            r"写操作", r"状态变化", r"getshell", r"webshell", r"敏感写", r"批量.*数据.*证据",
        )
    ))
    if login_ticket_case:
        check(
            "credential_ticket", follow_through,
            "登录成功/拿到 session/CAS 只是入场券，不是漏洞；需继续实证登录后的死规矩数据、越权、敏感写操作或具体业务系统危害",
            next_step="用 session_set 固化登录态，继续带登录态进系统测受限数据/越权/写操作/具体业务系统；只进个人中心不算",
        )

    # ---- 半成品：secret / CORS / 无验证码 / 第三方 key ----
    half_case = bool(re.search(r"secret|api[\s_-]?key|cors|硬编码|captcha.?register|无验证码|注册.*验证码|swagger|actuator|druid|nacos|默认配置|初始化密码|默认口令", head))
    if half_case and not _contains_any(low, _UTILIZATION_PATTERNS):
        check(
            "half_finished", False,
            "半成品线索：仅发现 secret/key/CORS/无验证码注册/Swagger/默认配置，未证明实际利用或下游危害",
            next_step="继续打穿：用密钥伪造签名调通接口、CORS 跨域窃取敏感接口数据、注册后登录测越权/导出/管理接口；打不穿写 deepen_lead",
        )

    # ---- 验证码类型区分 ----
    if re.search(r"captcha|验证码", head):
        is_sms_otp = bool(re.search(r"短信|手机|otp|sms|手机号", low))
        is_image_captcha = bool(re.search(r"图形|算术|图片验证码|图形验证码", low)) and not is_sms_otp
        if is_image_captcha:
            check("captcha_type", False, "图形/算术验证码明文回显只破自动化，无实际危害，不收",
                  level="blocker" if mode == "edusrc" else "warning",
                  next_step="EduSRC 放弃图形验证码回显；短信/手机 OTP 明文回显且能登录/改密才算")
        else:
            check("captcha_type", True, "验证码类线索按短信 OTP 口径核验，需证明登录/改密/接管")

    # ---- 上传类 ----
    if re.search(r"upload|文件上传|上传漏洞|上传接口", head):
        upload_ok = bool(re.search(r"getshell|webshell|解析执行|可执行|命令执行|content-type\s*[:=]?\s*text/html|text/html.*(?:同域|本站|目标域)|存储型\s*xss", low))
        check(
            "upload_impact", upload_ok,
            "文件上传未证明可解析执行 getshell，或同域 HTML/SVG 存储型 XSS；只传 txt/图片/第三方存储不够格",
            level="blocker" if mode == "edusrc" else "warning",
            next_step="上传最小无害脚本证明可被解析执行；或上传 HTML/SVG 到目标同域并以 text/html 访问证明存储型 XSS；否则写 deepen_lead",
        )

    # ---- 密码重置/改密是否只是正常短信验证 ----
    if re.search(r"密码重置|重置密码|找回密码|修改密码|改密|password.?reset|password.?change", head + "\n" + desc):
        has_2fa = bool(re.search(r"短信|手机验证码|邮箱验证码|验证码|otp", low))
        has_bypass = bool(re.search(r"绕过|回显|明文返回|无需验证|不需要验证|未校验|任意用户|接管|修改后.*登录|新密码.*登录|状态变化", low))
        if has_2fa and not has_bypass:
            check("password_reset_2fa", False,
                  "改密/重置需要短信或邮箱验证码属于正常第二因素，不算漏洞；必须能独立完成绕过/任意用户接管并证明状态变化",
                  next_step="寻找无需旧密码且无需第二因素，或验证码可被回显/绕过的链路，并证明新密码可登录")

    # ---- SQL 注入基线 ----
    if re.search(r"sql.?inj|sqli|sql注入|盲注|报错注入", head):
        baseline_ok = bool(re.search(r"基线|baseline|正常请求|单引号|闭合|布尔|延时|sleep|benchmark|union|报错.*差异|响应.*差异|数据.*取|库名|表名", low))
        if not baseline_ok and re.search(r"\b500\b", low):
            check("sqli_baseline", False,
                  "仅看到 500/报错不能判定 SQL 注入；正常请求也 500 可能是应用 bug，需基线对比",
                  level="warning", next_step="补测正常请求、单引号、闭合三点，并用布尔/延时/差异证明可控性")

    # ---- 开放重定向/CAS logout ----
    if re.search(r"open.?redirect|开放重定向|任意跳转|logout.*service|service.*redirect", head) and _contains_any(low, (r"logout", r"open.?redirect", r"开放重定向", r"任意跳转")):
        has_impact = bool(re.search(r"ticket|token|session|sso.*绕过|登录态劫持|受限业务|账号接管|窃取", low))
        if not has_impact:
            check("open_redirect", False,
                  "纯 Open Redirect / CAS logout 跳转通常不收；需同一报告打通 ticket/token/session 泄露、SSO 绕过或受限业务影响",
                  level="blocker" if mode == "edusrc" else "warning",
                  next_step="证明跳转能联动 token/ticket 泄露或登录态劫持；否则放弃")

    # ---- XSS 固定文本 ----
    if re.search(r"\bxss\b|跨站脚本|存储型|dom.?xss", head):
        if mode == "edusrc" and re.search(r"反射型|reflected|self.?xss", head):
            check("xss_stored_only", False, "EduSRC 只收存储型 XSS，反射型/Self-XSS 不收",
                  next_step="改找可落库的评论/留言/资料/工单等存储型位置；不做反射型")
        if re.search(r"存储型|stored|xss", head):
            has_fixed = XSS_FIXED_TEXT in blob
            check(
                "xss_fixed_text", has_fixed,
                f"XSS 验证文本未使用固定句子：「{XSS_FIXED_TEXT}」" if not has_fixed else "XSS 固定验证文本已使用",
                level="warning",
                next_step=f"用固定文本原样重测并截图/落库取证：{XSS_FIXED_TEXT}",
            )

    # ---- 企业模式专属 ----
    if mode == "enterprise":
        for pat, msg in _ENTERPRISE_DESTRUCTIVE_PATTERNS:
            if re.search(pat, blob, re.I):
                check("ent_redline", False, f"疑似触碰企业生产红线：{msg}",
                      next_step="改为只读/最小化验证：存在性验证、少量脱敏样本、绝不写删改/改密/拖库/落后门/压测")
        if re.search(r"批量导出|全表|脱库|拖库|全量数据|dump.*(?:全|all)|导出所有", blob, re.I):
            if not re.search(r"少量|样本|脱敏|单条|前\s*\d+\s*条", blob, re.I):
                check("ent_bulk_data", False, "企业模式禁止批量导出/拖全表；只取少量脱敏样本证明影响",
                      next_step="只保留 1-5 条脱敏样本与总量说明，证明危害即停")
        # 企业模式 · AI 辅助安全测试约束（ByteSRC Harness v1）红线检查
        for item in wumi_compliance.check_finding(data):
            check(
                item["id"], False, item["message"],
                level=item.get("level") or "blocker",
                next_step=item.get("next_step") or "按企业模式 AI 测试约束整改为最小化无害验证",
            )
        high_value_hit = _contains_any(low, _ENTERPRISE_HIGH_VALUE_PATTERNS)
        low_value_only = bool(re.search(r"版本号|内网\s*ip|phpinfo|路径泄露|公开接口|接口文档|swagger|空后台|菜单|默认配置", head))
        check(
            "ent_impact", high_value_hit and not (low_value_only and not high_value_hit),
            "未体现企业可接收的真实业务影响（受限业务数据/可用凭证或密钥/系统权限/任意用户接管/关键写操作/RCE/getshell）",
            next_step="沿现有线索继续打穿到受限数据、可用凭证、管理员权限、关键写操作或 RCE；打不穿就写 deepen_lead",
        )
    else:
        # 企业危险动作在 EduSRC 也只警告（避免误操作）
        for pat, msg in _ENTERPRISE_DESTRUCTIVE_PATTERNS:
            if re.search(pat, blob, re.I):
                check("safe_ops", False, f"证据/PoC 中出现破坏性操作：{msg}；验证应最小化、可逆、不破坏目标",
                      level="warning", next_step="改用无害最小 PoC，避免改动/删除真实数据或遗留后门")

    ok = len(blockers) == 0
    if not checks:
        checks.append({"id": "noop", "passed": True, "level": "ok", "message": "未命中额外规则"})
    return {
        "ok": ok,
        "mode": mode,
        "blockers": blockers,
        "warnings": warnings,
        "checks": checks,
        "next_steps": next_steps[:12],
        "fixed_xss_text": XSS_FIXED_TEXT if mode == "edusrc" else "",
        "doctrine_version": DOCTRINE_VERSION,
    }


# ---------------------------------------------------------------------------
# 结构化数据（供 API / UI）
# ---------------------------------------------------------------------------

def get_doctrine() -> dict[str, Any]:
    return {
        "version": DOCTRINE_VERSION,
        "title": "WUMI 规则说明",
        "subtitle": "EduSRC 与企业 SRC 双模式规则 · 证据驱动 · 最小化验证 · 操作安全",
        "fixed_xss_text": XSS_FIXED_TEXT,
        "sections": {
            "common": COMMON_RULES,
            "edusrc": EDUSRC_RULES,
            "enterprise": ENTERPRISE_RULES + wumi_compliance.doctrine_sections(),
            "opsec": OPSEC_RULES,
        },
    }
