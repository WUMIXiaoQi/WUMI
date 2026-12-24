# WUMI 5.2 特别版 · 实现说明

## 1. 总体架构

WUMI 5.2 特别版由四层构成，全部统一在 **WUMI 5.2 特别版** 品牌与数据体系之下：

| 层 | 职责 | 位置 |
|---|---|---|
| 作业引擎 | 多 Agent 调度、全时段状态机、执行器、查重、情报、通杀、扩大 | `app/agents/`、`app/orchestrator.py`、`app/tools/` |
| 融合层 | 能力路由、接口侦察、流量观测、事实/轨迹/续跑、前沿续测、提示词纪律 | `app/wumi/` |
| 准则层 | 通用 / 教育 / 企业 / 反溯源准则，交付前校准，报告口径 | `app/wumi/doctrine.py`、`skills/wumi-playbook/` |
| 体验层 | 作战中枢、任务看板、运行日志、漏洞库、情报库、系统配置 | `frontend/`、`web/dist/` |

## 2. 数据隔离与持久化

- 主业务库：`data/wumi.db`（任务、目标、漏洞、审核、情报、通杀）。
- 状态库：`data/wumi_state.db`（续跑现场、事实、轨迹、前沿状态）。
- 观测库：`data/wumi_traffic.db` + `data/wumi_blobs/`（HTTP 交换索引与大体积正文）。
- 所有库均为本地 SQLite；三个库可独立备份。

## 3. 核心能力模块

| 模块 | 位置 | 说明 |
|---|---|---|
| 能力资产 | `skills/`、`app/wumi/skills.py` | 48 项能力（47 专项 + 1 总纲）；frontmatter 解析；关键词路由；能力域聚合 |
| 接口侦察 | `app/wumi/recon.py` | 站点形态评分、页面/表单采集、参数与报错反推、鉴权门、权限树、同域 JS 抓取 |
| 流量观测 | `app/wumi/traffic.py`、`app/tools/executor.py` | 主动请求 + 侦察抓取自动入库；搜索 / 详情 / 大正文分段读取 |
| 记忆资产 | `app/wumi/state.py`、`resume.py` | 事实（可信度/证据/尝试）、执行轨迹、真续跑、前沿状态 |
| 前沿续测 | `app/wumi/frontier.py`、`app/orchestrator.py` | 未测前沿驱动，带无进展保护与轮次上限 |
| 准则体系 | `app/wumi/doctrine.py` | 双模式提示词块、固定 XSS 验证文本、结构化准则、本地验收器 |
| 反溯源 | `app/wumi/opsec.py` | `WUMI_ACTIVE_PROXY` 统一代理；被动查询直连；本地回环绕过 |
| 交付前校准 | `acceptance_check` 工具、`/api/wumi/acceptance/check`、报告抽屉卡片 | 证据闭环、口径一致性、完整性、生产红线 |
| 中枢界面 | `frontend/src/views/WumiHubView.vue` | 指挥甲板、KPI、时序曲线、能力矩阵、健康环图、准则覆盖、能力/观测/记忆/准则/健康全功能 |
| 启动器 | `run_wumi.py`、`start_wumi.bat`、`start_wumi.sh` | 依赖探测、条件启用 vendor、自动补齐、日志、端口探测、环境体检 |

## 4. 关键调用链

```text
Worker.run()
  ├─ 系统提示词 + 双模式准则块 + 能力路由摘要
  ├─ 工具集：核心工具 + 会话工具 + 14 项融合工具 + acceptance_check
  ├─ 续跑现场载入 → 逐轮实证 → 事实/轨迹落盘 → 续跑现场结构化保存
  └─ submit_finding → 本地验收器门禁 → 通过后进入复核
executor.http_request()
  └─ 统一出口策略 → 流量观测入库
recon.api_recon()
  └─ 侦察抓取 → 流量观测入库 → 接口/参数/鉴权门/权限树
orchestrator
  └─ 复核结果落库 → 前沿续测判定 → 自动深挖/再派
```

## 5. 中枢视觉与数据

- **指挥甲板**：就绪指数环（0–100）、通道状态卡、就绪文案。
- **核心指标**：能力矩阵、观测资产、事实沉淀、执行轨迹、作业现场、就绪指数。
- **行动脉络**：近 14 日流量 / 事实 / 轨迹时序曲线与累计值（`/api/wumi/timeline`）。
- **能力覆盖矩阵**：七大能力域占比条（`/api/wumi/stats` → `skill_domains`）。
- **运行健康**：正常 / 建议 / 校准环图与占比。
- **准则体系覆盖**：通用 / 教育 / 企业 / 反溯源四维覆盖度。
- **功能矩阵**：任务看板、运行日志、全局漏洞库、情报库、硬骨头库、系统配置一键直达，原有页面完整保留。

## 6. 本次完善与修复

- 启动器：移除 UTF-8 BOM 与 `/dev/null` 误写；GBK + CRLF；条件启用 vendor；自动补齐依赖；日志 UTF-8 输出。
- 融合层：`classify_site` / `detect_auth_gates` 传入 URL 真正生效并补抓同域 JS；侦察流量入库；报错参数提取修复；长上下文续跑结构化压缩；技能 frontmatter 解析修复；非主线程启动信号注册保护。
- 新能力：双模式准则体系、固定 XSS 验证文本、本地验收器、反溯源代理、中枢页面、活动时序与统计聚合。
- 品牌与体验：全站来源与署名仅保留 **WUMI 5.2 特别版**；顶部移除无关入口；中枢采用量化可视与克制高级的文案体系。

## 7. 验证

- `python -m pytest -q tests`：60 项全部通过（准则 / 融合逻辑 / API / 启动器）。
- `python tests/test_wumi_selftest.py`：通过（48 项能力 / 15 项工具）。
- Windows `start_wumi.bat --check`：通过。
- 实际重启服务后 `/health`、`/api/wumi/*`、界面资源、中枢六分区交互均验证通过；无头浏览器检查无控制台错误。

---

## 8. 2026-12-22 增强（对照 AutoHunter 新旧全量对比二开）

### 新增能力

| 能力 | 位置 | 说明 |
|---|---|---|
| 参数触发矩阵 | `app/wumi/param_matrix.py` | 从 JS 调用点反推「操作→参数」，标出 unique_params（ids[] / exportType / sortField / order / path）与 high_value_params；接入 `api_recon.phases.param_matrix`，新工具 `param_matrix` |
| 运行时收割 | `app/wumi/runtime.py` | Playwright 无头浏览器：XHR/fetch 捕获（请求体/参数/响应进流量库）、CDP WebSocket 帧录制 + 帧内 REST 路径、加密参数明文 Hook（JSON.stringify/CryptoJS/JSEncrypt/sm2/sm4/encrypt/sign）、反调试 bypass、React Fiber 路由、localStorage/sessionStorage 键、轻量菜单/链接路由覆盖；**没装浏览器时优雅降级**。新工具 `runtime_harvest`，`api_recon` 支持 `use_runtime` |
| 否定复核 | `app/wumi/recheck.py` + `orchestrator` | no_vuln 但检测到「WAF/403 多次命中且请求少 / summary 自曝只试过一次 / 轮数少且 0 条事实」时，自动换手法复核一次（`WUMI_RECHECK_MAX`，事件 `auto_recheck`） |
| 串行链 depends_on | `app/tools/schemas.py` finish + `Target.depends_on` + `orchestrator` | worker 可声明依赖同任务其他目标（`finish.depends_on`），依赖完成前暂缓派发；自动丢弃自依赖/反向依赖/不存在目标 |
| steer_work | `app/wumi/tools.py` + `state.worker_steers` | worker 给自己/后续 worker 下纠偏指令，每轮状态块自动注入 |
| 否定复核/纠偏/依赖状态 | `app/wumi/state.py` 新表 | `recheck_state` / `worker_steers`（自动建表，老库无需迁移） |

### 稳定性与吞吐修复

- `api_recon` 过滤静态资源（.js/.css/图片/字体等），修复 `_upload/tpl/.../jquery.min.js` 被误报为 `upload_endpoint` 排在最前的问题。
- `crawl_mpa` 不再把脚本/样式 URL 当页面爬（单独记 `scripts_count`）。
- `classify_site` 对中大型门户站点放宽 MPA 信号。
- LLM 客户端：timeout/network 类重试收紧到 `LLM_TIMEOUT_RETRIES`（默认 2）；新增进程级熔断（连续 5 次 timeout/network → 冷却 60s 快速失败），避免上游卡顿时所有 worker 一起陪等 10 分钟。
- **LLM 超时原地等待恢复**：worker 遇到 timeout / network / rate_limit / upstream 错误不再立刻返回 error 被收回，而是原地 emission `llm_waiting` 并指数退避（5s→30s）重试同一轮 LLM 调用；期间每轮保存续跑现场、心跳/活跃度持续刷新、等待时间不计入 worker 最大墙钟；恢复后 emit `llm_recovered` 继续原对话。单次最长等待 `WORKER_LLM_WAIT_MAX_SEC`（默认 1800s，0=一直等），等满上限或非瞬时错误（auth/quota）才回退旧的回队逻辑。
- 提示词：纪律块增加串行链/自我纠偏条款，工具提示加入 runtime_harvest / param_matrix / steer_work。
- 任务续跑保持既有真续跑（worker_turns + 每轮落库 + 启动恢复）。

### 企业模式 AI 辅助安全测试约束（ByteSRC Harness v1）

- 新增 `app/wumi/compliance.py`：固化企业项目 AI-Assisted Security Testing Constraints（角色与优先级、HTTP 方法分级、
  验证即止、授权边界锁死、全程留痕、响应熔断、高频漏洞场景、MUST NOT 清单、高风险无害化执行、CONFIG 验证地址、SELF-CHECK）。
- 注入位置：企业模式 worker 系统提示词（`doctrine.worker_block("enterprise")`）、复核提示词、
  报告助手提示词、交付前验收器（`acceptance_check` 企业分支额外红线检查：凭据继续使用 / 删改审计日志 /
  内网与云元数据地址 / 容器逃逸 / 破坏性命令）、中枢规则页（`get_doctrine().sections.enterprise` 新增两组约束）。
- 运行期命令守卫（`app/tools/guard.py`）：企业模式下额外拦截云元数据/内网地址、容器逃逸（nsenter/docker.sock 等）、
  审计日志删除清空命令。
- 新技能 `skills/enterprise-harness/SKILL.md`（可按关键词 `enterprise-harness` / `企业模式 测试约束` 路由/加载）。
- CONFIG 可通过 `WUMI_HARNESS_VERIFY_DOMAIN`（默认 `src-ssrf.bytedance.net`）与 `WUMI_HARNESS_VERIFY_PATH`（默认 `/ssrf`）覆盖。
- EduSRC 模式不注入该约束（保持双模式隔离）。

### 验证

- `python -m pytest -q tests`：78 项全部通过（新增：企业模式 Harness 注入 / 验收红线 / 命令守卫）。
- `python -m compileall -q app run_wumi.py`：通过。


---

## 9. 2026-12-24 上游同步（AutoHunter 2a064fe → 1c12213）

WUMI 5.2 特别版的 AutoHunter 基线原为 `2a064fe`（2026-07-21），本次以三方合并方式同步上游最新
`1c12213`（2026-12-01，共 159 个提交），WUMI 融合层与双模式能力保持不变。

### 来自上游的新能力

- **LLM 端点池 / 协议适配**：多端点权重轮询、失败切换与分级冷却（`LLM_PROVIDER_MODE` / `LLM_PROVIDERS_JSON`）、
  Anthropic Messages / OpenAI Chat 协议自动适配、forced tool_choice 与 max_tokens 兼容降级、
  `LLM_EXTRA_HEADERS` 自定义请求头、无原生工具调用模型的提示词模拟。
- **代理池**：任务级代理池配置与 WAF 封禁时自动换出口（`app/proxy_service.py`、`/api/proxy`）。
- **备份与恢复**：设置页导出/导入备份（`app/backup.py`），可选打包工作目录。
- **列表置顶**：任务 / 漏洞 / 资产列表置顶；**复审队列导出** Markdown / EduSRC JSON。
- **LLM 中断续挖**：`resume_context` 保存工作笔记、会话态、已挖轮次，回队后继续（与 WUMI 真续跑互补）。
- **其他稳定性**：`/tmp` 与工作目录自动清理、页面请求独立数据库连接、静态资源哈希长期缓存、
  SQLite 读事务前移与 WAL 截断、黑洞 DNS/回环地址防护、5xx 冷却目标不占搜集水位等。
- **前端**：外观偏好服务端持久化（`uiTheme.js`）、令牌输入弹窗、`keep-alive` 页面缓存、
  任务页签与通杀列增强（WUMI 侧继续沿用「同类验证」文案）。

### WUMI 融合层合并说明

- 保留 WUMI 反溯源出口（`WUMI_ACTIVE_PROXY`）：代理池未启用时，持久 HTTP 客户端与 `run_shell`
  子进程自动套用 opsec 代理（回环默认绕过）；代理池启用时优先代理池出口。
- 保留 WUMI 流量录制（`wumi_traffic.record_exchange`）、LLM 超时原地等待恢复、进程级熔断、
  WUMI 真续跑、前沿续测、否定复核、交付前自检、双模式准则注入与报告助手改稿能力。
- 修复上游新增测试用 `Worker.__new__` 构造时的 WUMI 属性缺失（`_wumi_*` / `src_rules`）。
- 修复 `app/fofa/client.py` 缺少 `import os` 的问题。
- 重新构建 `web/dist`（Vite 5）。

### 验证

- `python -m pytest -q tests`：490 项通过；7 项失败均为上游 1c12213 在当前环境同样存在的既有失败
  （`test_task_model_probe` ×2、`test_perf_hardening` ×2、`test_llm_cooldown_flow` ×2、`test_llm_provider_pool` ×1）。
- `python tests/test_wumi_selftest.py`：通过（49 项能力 / 18 项工具）。
- `python -m compileall -q app run_wumi.py`、`python run_wumi.py --check`：通过。
- 本地启动 `uvicorn app.main:app` 冒烟：`/health`、`/api/about`、`/api/wumi/*` 均 200。
