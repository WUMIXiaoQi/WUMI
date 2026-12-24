# WUMI 5.2 特别版

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/Backend-FastAPI-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Vue](https://img.shields.io/badge/Frontend-Vue%203-42b883?logo=vuedotjs&logoColor=white)](https://vuejs.org/)
[![License](https://img.shields.io/badge/License-CC%20BY--NC%204.0-lightgrey)](LICENSE)
[![Based on AutoHunter](https://img.shields.io/badge/Based%20on-AutoHunter-1c12213-blue)](https://github.com/StanleyNull/AutoHunter)

**AI 自主漏洞挖掘 · 多 Agent 协同 · 全时段自动作业 · 双模式准则引擎**

> 仅用于已获明确授权的安全测试与研究。请遵守当地法律法规与目标授权范围。

> [!WARNING]
> **只测已经书面授权的目标。** 本工具采用 Apache License 2.0，未授权使用的后果由使用者承担。
> 删除操作有限制，但模型仍可能在个别情况下改动或删除少量数据。使用即表示你了解并自行承担后果。问题请提 Issue。

> [!NOTE]
> 🌱 抛砖引玉，欢迎 Star / Issue / 二次开发。

---

## 目录

- [这是什么](#这是什么)
- [功能亮点](#功能亮点)
- [快速开始](#快速开始)
- [创建任务](#创建任务)
- [必填与推荐配置](#必填与推荐配置)
- [运维与长期运行](#运维与长期运行)
- [注意事项与避坑](#注意事项与避坑)
- [技术栈](#技术栈)
- [贡献与反馈](#贡献与反馈)
- [贡献者](#贡献者)
- [如何成为 Contributor](CONTRIBUTORS.md)
- [许可协议](#许可协议)

---

## 产品定位

WUMI 5.2 特别版是面向教育与企业的双模式智能作业平台。它把能力资产、行动脉络、证据闭环和运行健康收束到同一个作战中枢里：目标接入手动或自动测绘，作业侧以真实请求取证，复核侧按双模式准则校准，交付侧以可复现证据链沉淀。

核心体验：

- **统一作战中枢**：态势总览、能力图谱、流量观测、记忆资产、准则体系、运行健康六位一体。
- **量化可视**：就绪指数环、能力覆盖矩阵、14 日行动脉络曲线、准则覆盖基线、健康探针分布。
- **真实功能矩阵**：任务看板、实时运行日志、全局漏洞库、情报库、硬骨头库、报告与交付校准全部保留并直达。
- **双模式准则**：教育模式与企业模式分别内置验收口径、完整性清单、生产红线与报告规范。
- **真实证据链**：请求 / 响应同次自洽，写操作旁路回读，交付前本地校准。
- **反溯源出口**：被动测绘直连，主动流量可通过统一代理出口；全链路最小化验证。
- **稳定启动**：跨平台启动器负责依赖探测、自动补齐、日志落盘与环境体检。

---

## 快速开始

### 从源码运行（推荐先看这里）

```bash
git clone https://github.com/WUMIXiaoQi/WUMI.git
cd WUMI
python -m pip install -r requirements.txt
python run_wumi.py
```

启动后访问 `http://127.0.0.1:18800/`。首次使用在右上角「设置」中填入 OpenAI 兼容模型 API 密钥即可开始。

> 仓库已包含构建好的前端资源 `web/dist/`，无需安装 Node.js 即可直接运行；修改前端源码后再执行 `cd frontend && npm install && npm run build`。

### Windows 一键启动

双击 `start_wumi.bat`（或在该目录运行 `python run_wumi.py`）：

1. 自动定位可用的 Python（3.10+，推荐 3.13；可用环境变量 `WUMI_PYTHON` 指定）；
2. 若目录中存在 `vendor/`（发布安装包可选附带；源码仓库不包含该目录），且为 Windows x64 + Python 3.13，则使用离线依赖补齐；
3. 依赖缺失时自动执行 `pip install -r requirements.txt`；
4. 自动准备 `data / work / logs`，启动 `http://127.0.0.1:18800/` 并打开浏览器；
5. 服务已在运行时直接打开页面；日志写入 `logs/wumi.log`。

### 环境体检与测试

```bash
python -m pip install -r requirements.txt
python run_wumi.py --check                # 仅体检：Python/依赖/路径/技能/界面/出口
python run_wumi.py                        # 启动并打开浏览器
python run_wumi.py --no-browser --port 18800
python -m pytest -q tests                 # 自动化测试（使用临时库隔离）
python -m compileall -q app run_wumi.py
```

### Docker 部署

```bash
cp .env.example .env    # 编辑 .env，至少填入 LLM_API_KEY
bash scripts/install.sh # 或：bash scripts/deploy.sh build
```

入口：

- 任务页：`http://127.0.0.1:18800/`
- **WUMI 中枢**：`http://127.0.0.1:18800/#/wumi`
- 接口文档：`http://127.0.0.1:18800/docs`

### 首次使用流程

1. 打开页面 → 右上角 **设置**，填入有效的 OpenAI 兼容模型 API 密钥与模型名，保存；
2. 进入 **WUMI 中枢 → 运行健康**，确认模型通道已接入、依赖与界面资源正常；
3. 测绘通道为可选项：未接入时可直接使用「手动清单 / 单站协作」；
4. 需要反溯源出口时，在 `.env` 配置 `WUMI_ACTIVE_PROXY` 后重启服务；
5. 回到中枢，顶部就绪指数与通道状态会自动同步。

<details>
<summary><b>🔧 手动部署（不用 install.sh）</b></summary>

## 核心能力

### 1. 能力资产（48 项）

- 47 个安全专项能力 + 1 个作战总纲（`skills/`）。
- 纯本地关键词路由 + 按需加载，避免提示词膨胀。
- 中枢「能力图谱」支持检索、全文阅读、能力域覆盖度可视化。

### 2. 双模式准则体系（`app/wumi/doctrine.py` + `skills/wumi-playbook/`）

- **通用准则**：漏洞 = 已证明的真实影响；先基线后变体；写操作旁路回读；凭证成功只是入场券；公开接口先排除；完整性清单。
- **教育模式**：敏感信息四类口径、未授权三选一门槛、只收存储型 XSS、固定验证文本、投入优先级与打包提交规范。
- **企业模式**：高价值影响口径、生产红线（不改不删不批量不压测不落持久后门）、证据与报告规范。
- **反溯源**：被动查询与主动探测分流、统一代理出口、最小化请求与身份隔离。
- **生效位置**：作业提示词、复核提示词、报告助手、交付前校准、中枢准则体系页面。

### 3. 交付前校准（`acceptance_check`）

- 作业侧工具 + API `/api/wumi/acceptance/check` + 报告抽屉校准卡。
- 覆盖证据闭环、写操作回读、口径一致性、敏感信息口径、生产红线与完整性清单。
- 将校准建议回注证据备注，不阻断真实有效结论。

### 4. 流量观测与记忆资产

- `http_request` 与侦察抓取自动入库（SQLite + blob）。
- 事实库、执行轨迹、断点续跑、前沿队列全部可检索、可回看。
- 断点续跑使用结构化压缩，长上下文保持 JSON 完整；正常收尾自动归仓。

### 5. 反溯源出口（`app/wumi/opsec.py`）

- 配置 `WUMI_ACTIVE_PROXY=socks5h://host:port` 或 `http://host:port`。
- 主动请求、侦察抓取、JS 抓取、`run_shell` 统一走代理；本地回环默认绕过。
- 被动测绘查询不经过主动代理。

### 6. 稳定启动与运行体检

- `run_wumi.py`：依赖探测、条件启用 vendor、自动补齐、日志 tee、端口探测、`--check` 体检。
- `start_wumi.bat`：GBK + CRLF + 无 BOM，自动探测 Python，失败保留窗口并提示日志。
- `/api/wumi/doctor`：依赖、路径、能力资产、界面资源、模型/测绘/出口通道、规则探针全覆盖。

---

## 中枢可视化与功能入口

| 模块 | 呈现 |
| --- | --- |
| 指挥甲板 | 就绪指数环、状态标签、模型/测绘/出口策略三通道卡 |
| 核心指标 | 六项 KPI：能力矩阵、观测资产、事实沉淀、执行轨迹、作业现场、就绪指数 |
| 行动脉络 | 近 14 日流量 / 事实 / 轨迹三序列曲线与总计 |
| 能力覆盖矩阵 | 七大能力域覆盖度与占比条 |
| 运行健康 | 正常 / 建议 / 校准分布环图与占比 |
| 准则体系覆盖 | 通用 / 教育 / 企业 / 反溯源四维覆盖度 |
| 作战流水线 | 目标接入 → 智能实证 → 复核校准 → 交付沉淀 |
| 功能矩阵 | 任务看板、运行日志、全局漏洞库、情报库、硬骨头库、系统配置一键直达 |

> 原有任务看板、实时运行日志、全局漏洞库、情报库、硬骨头库、报告抽屉等页面全部保留，并在中枢提供直达入口。

---

## 主要接口

| 接口 | 说明 |
| --- | --- |
| `GET /api/wumi/about` | 版本与能力清单 |
| `GET /api/wumi/stats` | 中枢统计（能力域 / 流量 / 记忆 / 准则覆盖） |
| `GET /api/wumi/timeline?days=14` | 近 N 日活动时序 |
| `GET /api/wumi/doctrine` | 双模式准则全文 |
| `GET /api/wumi/doctor` | 运行健康探针 |
| `POST /api/wumi/acceptance/check` | 本地交付前校准 |
| `GET /api/wumi/skills` / `GET /api/wumi/skills/search?q=` / `GET /api/wumi/skills/{name}` | 能力清单 / 检索 / 全文 |
| `GET /api/wumi/traffic/recent` / `GET /api/wumi/traffic/search` / `GET /api/wumi/traffic/{id}` | 观测数据 |
| `GET /api/wumi/facts` / `GET /api/wumi/traces` | 事实与执行轨迹 |
| `GET /api/wumi/resume` / `GET /api/wumi/frontier` | 续跑现场与前沿队列 |

---

## 环境变量

复制 `.env.example` 为 `.env` 按需配置：

| 变量 | 说明 |
| --- | --- |
| `LLM_BASE_URL` / `LLM_API_KEY` / `LLM_MODEL` | OpenAI 兼容模型通道 |
| `FOFA_KEY` / `FOFA_BASE_URL` | 测绘通道（可选） |
| `DB_PATH` / `WUMI_STATE_DB` / `WUMI_TRAFFIC_DB` | 主库 / 状态库 / 观测库 |
| `WORKER_WORK_ROOT` | 作业工作目录 |
| `WUMI_ACTIVE_PROXY` | 主动流量代理出口 |
| `WUMI_PROXY_BYPASS` | 代理绕过主机（默认本机回环） |
| `WUMI_RESUME_MAX_CHARS` | 续跑上下文体积上限（结构化压缩） |
| `WUMI_MAX_FRONTIER_ROUNDS` | 前沿续测最大轮次 |
| `WUMI_RECHECK_MAX` | 否定复核（换手法再打一轮）每目标次数，默认 1 |
| `WUMI_RUNTIME_ENABLED` / `WUMI_BROWSER_PATH` | 运行时收割开关 / 指定 Chromium 路径（未装 Playwright 自动降级） |
| `LLM_TIMEOUT_RETRIES` / `LLM_CIRCUIT_THRESHOLD` / `LLM_CIRCUIT_COOLDOWN` | LLM 超时重试次数 / 熔断阈值 / 冷却秒数 |

网页「设置」中保存的配置会写入数据库并优先生效；运行健康页仅展示是否接入，不显示密钥明文。

---

## 目录结构

```text
WUMI 5.2 特别版/
├── app/
│   ├── wumi/                 # 融合层：skills / recon / traffic / state / resume / frontier /
│   │                         #         tools / prompt_blocks / doctrine / opsec
│   ├── api/                  # 任务、审核、设置与 /api/wumi/*
│   ├── agents/               # 搜集、作业、复核、通杀、扩大
│   ├── tools/                # 执行器、守卫、JS 分析、WAF 建议、解码
│   ├── engines/              # 测绘引擎
│   ├── llm/                  # 兼容客户端
│   └── db/                   # ORM 与会话
├── skills/                   # 48 项能力资产
├── frontend/                 # 前端源码（含 WumiHubView 中枢）
├── web/dist/                 # 已构建界面资源
├── assets/                   # 图标等静态资源
├── tests/                    # 自动化测试（临时库隔离）
├── run_wumi.py               # 跨平台启动器
├── start_wumi.bat / .sh      # Windows / Linux 启动入口
├── .env.example
└── README.md
```

---

## 增强能力（对照 AutoHunter 新旧对比二开）

- **参数触发矩阵**（`param_matrix`）：从 JS 调用点反推「操作 → 参数」，高亮 `ids[]`、`exportType`、`sortField` 等操作独有参数；`api_recon` 自动附带。
- **运行时收割**（`runtime_harvest`）：可选 Playwright 无头浏览器，抓 XHR/fetch 接口与参数、WebSocket 帧、localStorage 鉴权键、加密前明文 Hook、反调试、React 路由；环境无浏览器时自动降级，不影响主流程。
- **否定复核**（`app/wumi/recheck.py`）：草率或被 WAF 挡死的 no_vuln 会自动换手法复核一次。
- **串行链**（`finish.depends_on`）与 **自我纠偏**（`steer_work`）：支持跨目标依赖等待与定向纠偏指令。
- **稳定性**：LLM 超时重试收紧 + 进程级熔断；`api_recon` 过滤静态资源噪声；`crawl_mpa` 不再把 JS 当页面。

## 自检与测试

```bash
python run_wumi.py --check
python tests/test_wumi_selftest.py
python -m pytest -q tests
python -m compileall -q app run_wumi.py
```

测试通过 `tests/conftest.py` 自动使用独立临时库，不触碰 `data/` 真实数据。

**备份 / 迁移**：设置页「数据备份」可导出一致的 SQLite 快照（可选打包工作目录）并上传恢复，这是主路径。服务器默认不自动堆快照；若点「在服务器覆盖留一份」，只覆盖 `data/backups/autohunter-latest.db.gz` 这一份，空间不够会拒绝以免把库盘写满。不要用 `cp autohunter.db` 当备份——WAL 模式下直接拷文件很容易拷到半截库。

## 开源说明与致谢

- 本项目基于 [StanleyNull/AutoHunter](https://github.com/StanleyNull/AutoHunter) 二次开发（已同步上游 `1c12213`，2026-12-01），保留原作者的版权与署名（StanleyNull）。
- WUMI 5.2 特别版在原有核心之上，新增/重做了统一中枢、双模式准则体系、交付前校准、流量观测、事实与续跑记忆、前沿续测、企业 Harness、参数矩阵、否定复核与稳定性增强等能力。
- 许可协议：请遵守随仓库提供的 [`LICENSE`](LICENSE)（CC BY-NC 4.0，非商业）与 [`LICENSE-ARTEX`](LICENSE-ARTEX)（AGPL-3.0）；相关署名见 [`NOTICE`](NOTICE)。
- 欢迎在保留版权与许可声明的前提下 Fork、提交 Issue / PR 一起完善。
- ⚠️ 本项目仅用于已获得明确书面授权的安全测试、漏洞研究与教学场景。
