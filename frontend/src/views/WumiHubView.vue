<script setup>
import { computed, onMounted, ref, watch } from "vue";
import { useRouter } from "vue-router";
import { api } from "../api.js";
import { copyText } from "../clipboard.js";

const router = useRouter();
const loading = ref(true);
const loadError = ref("");
const toastMsg = ref("");
const tab = ref("overview");

const stats = ref(null);
const doctor = ref(null);
const doctorLoading = ref(false);
const doctrine = ref(null);
const timeline = ref({ items: [], totals: { traffic: 0, facts: 0, traces: 0, total: 0 } });
const skills = ref([]);
const skillQuery = ref("");
const skillHits = ref([]);
const skillSearching = ref(false);
const activeSkill = ref(null);
const skillLoading = ref(false);

const trafficHost = ref("");
const trafficBody = ref("");
const trafficMethod = ref("");
const trafficStatus = ref("");
const trafficRows = ref([]);
const trafficLoading = ref(false);
const trafficSelected = ref(null);
const trafficDetailLoading = ref(false);
const trafficSearched = ref(false);

const memoryTab = ref("facts");
const facts = ref([]);
const factQuery = ref("");
const traces = ref([]);
const traceQuery = ref("");
const resumeTurns = ref([]);
const frontiers = ref([]);
const resumeDetail = ref(null);
const memoryLoading = ref(false);

const doctrineMode = ref("common");
const acceptMode = ref("edusrc");
const acceptJson = ref("");
const acceptBusy = ref(false);
const acceptResult = ref(null);
const acceptError = ref("");

const TABS = [
  { id: "overview", label: "总览", no: "01" },
  { id: "skills", label: "能力", no: "02" },
  { id: "traffic", label: "流量", no: "03" },
  { id: "memory", label: "状态与记录", no: "04" },
  { id: "doctrine", label: "规则", no: "05" },
  { id: "doctor", label: "运行状态", no: "06" },
];
const DOCTRINE_MODES = [
  { id: "common", label: "通用规则" },
  { id: "edusrc", label: "教育模式" },
  { id: "enterprise", label: "企业模式" },
  { id: "opsec", label: "操作安全" },
];
const MEMORY_TABS = [
  { id: "facts", label: "事实库" },
  { id: "traces", label: "执行记录" },
  { id: "resume", label: "续跑现场" },
  { id: "frontier", label: "待测队列" },
];

const SAMPLE_FINDING = {
  vuln_type: "unauthorized_access",
  title: "[示例大学] - 教务系统 - 未授权接口可读取敏感数据",
  severity_claimed: "高危",
  target_url: "https://jw.example.edu.cn/api/student/list",
  owner: "示例大学（域名/页脚/备案确认）",
  description: "接口未鉴权，可直接读取学生身份证号与密码哈希，已取样证明。",
  steps: ["直接请求列表接口", "响应返回 200 与真实学生数据样本"],
  poc: "curl -s 'https://jw.example.edu.cn/api/student/list?page=1&size=2'",
  raw_request: "GET /api/student/list?page=1&size=2 HTTP/1.1\nHost: jw.example.edu.cn",
  raw_response: "HTTP/1.1 200 OK\nContent-Type: application/json\n\n{\"rows\":[{\"name\":\"张三\",\"idCard\":\"...\",\"passwordHash\":\"...\"}]}",
  evidence: { extracted_data_sample: "张三 / 身份证号 / 密码哈希样本（脱敏）" },
  kill_chain: [{ method: "接口侦察", detail: "api_recon 提取到 /api/student/list" }],
  self_check: { info_leak_hits_strict_list: true },
};

const PALETTE = ["accent", "sky", "mint", "amber", "violet", "rose"];

function toast(m) {
  toastMsg.value = m;
  setTimeout(() => { if (toastMsg.value === m) toastMsg.value = ""; }, 2600);
}

function fmtTime(ts) {
  if (!ts) return "—";
  const d = new Date(Number(ts) * 1000);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleString("zh-CN", { hour12: false });
}

function clip(s, n = 120) {
  const t = String(s ?? "");
  return t.length > n ? `${t.slice(0, n)}…` : t;
}

function pretty(v) {
  if (v === null || v === undefined || v === "") return "—";
  if (typeof v === "string") {
    try { return JSON.stringify(JSON.parse(v), true, 2); } catch { return v; }
  }
  try { return JSON.stringify(v, true, 2); } catch { return String(v); }
}

/* ---------------- 量化可视化计算 ---------------- */

const healthCounts = computed(() => {
  const checks = doctor.value?.checks || [];
  const ok = checks.filter((c) => c.status === "ok").length;
  const warn = checks.filter((c) => c.status === "warn").length;
  const error = checks.filter((c) => c.status === "error").length;
  return { ok, warn, error, total: checks.length || 0 };
});

const healthPercent = computed(() => {
  const c = healthCounts.value;
  if (!c.total) return { ok: 0, warn: 0, error: 0 };
  return {
    ok: Math.round((c.ok / c.total) * 100),
    warn: Math.round((c.warn / c.total) * 100),
    error: Math.round((c.error / c.total) * 100),
  };
});

const readinessScore = computed(() => {
  const c = healthCounts.value;
  const d = doctor.value;
  if (!d || !c.total) return 0;
  let score = ((c.ok + c.warn * 0.45) / c.total) * 100;
  if (!d.llm?.configured) score = Math.min(score, 86);
  if (!d.deps?.ok) score = Math.min(score, 62);
  return Math.max(0, Math.round(score));
});

const readinessLabel = computed(() => {
  const s = readinessScore.value;
  if (s >= 94) return "已就绪";
  if (s >= 80) return "基本就绪";
  if (s >= 60) return "部分未配置";
  return "未配置";
});

const readinessTone = computed(() => {
  const s = readinessScore.value;
  return s >= 94 ? "ok" : s >= 80 ? "accent" : "warn";
});

const readinessHeadline = computed(() => {
  if (!doctor.value) return "正在读取运行状态";
  const d = doctor.value;
  if (d.deps?.ok && d.llm?.configured && !d.errors) return "已就绪，可以开始任务";
  if (d.deps?.ok && !d.llm?.configured) return "运行环境正常，配置模型 API 后即可开始";
  if (!d.deps?.ok) return "运行环境有未完成的配置项";
  return "基本可用，仍有少量配置项可补充";
});

const readinessHint = computed(() => {
  const d = doctor.value;
  if (!d) return "";
  if (!d.deps?.ok) return "请查看「运行状态」中的检查项并补齐依赖。";
  if (!d.llm?.configured) return "在「系统配置」中填写模型 API 密钥即可开始任务。";
  if (!d.proxy?.configured) return "核心通道已连接；如需代理出口，可在环境变量中配置主动代理。";
  return "模型、测绘与出口策略均已就绪，活动数据会实时汇入本页。";
});

const readinessRing = computed(() => {
  const C = 2 * Math.PI * 52;
  const v = readinessScore.value / 100;
  return { C, dash: `${(C * v).toFixed(2)} ${C.toFixed(2)}`, offset: 0 };
});

const healthDonut = computed(() => {
  const C = 2 * Math.PI * 42;
  const c = healthCounts.value;
  const total = c.total || 1;
  const specs = [
    { key: "ok", label: "正常", value: c.ok, color: "var(--ok)" },
    { key: "warn", label: "提示", value: c.warn, color: "var(--warn)" },
    { key: "error", label: "异常", value: c.error, color: "var(--danger)" },
  ];
  let acc = 0;
  const segments = specs.map((sp) => {
    const frac = sp.value / total;
    const len = frac * C;
    const seg = { ...sp, frac, percent: Math.round(frac * 100), dash: `${len.toFixed(2)} ${(C - len).toFixed(2)}`, offset: (-acc * C).toFixed(2) };
    acc += frac;
    return seg;
  });
  return { C, segments };
});

const channels = computed(() => {
  const d = doctor.value || {};
  return [
    {
      key: "model", label: "模型通道", icon: "◇",
      state: d.llm?.configured ? "online" : "standby",
      status: d.llm?.configured ? "已接入" : "待接入",
      detail: d.llm?.configured ? `${d.llm.model || "Model"} · ${d.llm.base_url || ""}` : "未配置（在「系统配置」中填写）",
      action: "配置", target: "settings",
    },
    {
      key: "mapping", label: "测绘通道", icon: "◎",
      state: d.fofa?.configured ? "online" : "standby",
      status: d.fofa?.configured ? "已接入" : "可选",
      detail: d.fofa?.configured ? (d.fofa.base_url || "已连接") : "手动清单与单站协作可直接使用",
      action: "配置", target: "settings",
    },
    {
      key: "proxy", label: "出口策略", icon: "⌁",
      state: d.proxy?.configured ? "online" : "standby",
      status: d.proxy?.configured ? "代理出口" : "直连出口",
      detail: d.proxy?.configured ? (d.proxy.proxy || "已启用") : "未配置（可选）",
      action: "详情", target: "doctor",
    },
  ];
});

const skillDomains = computed(() => stats.value?.skill_domains || []);

const domainMax = computed(() => Math.max(1, ...skillDomains.value.map((d) => d.count || 0)));

const doctrineMetrics = computed(() => {
  const src = stats.value?.doctrine || {};
  const labels = { common: "通用规则", edusrc: "教育模式", enterprise: "企业模式", opsec: "操作安全" };
  return ["common", "edusrc", "enterprise", "opsec"].map((key, i) => ({
    key,
    label: labels[key],
    sections: src[key]?.sections || 0,
    items: src[key]?.items || 0,
    tone: PALETTE[i % PALETTE.length],
  }));
});

const doctrineItemMax = computed(() => Math.max(1, ...doctrineMetrics.value.map((m) => m.items || 0)));

const timelineChart = computed(() => {
  const items = timeline.value?.items || [];
  const W = 680, H = 210, L = 26, R = 18, T = 16, B = 30;
  const n = Math.max(items.length, 1);
  const vals = [];
  items.forEach((it) => vals.push(it.traffic, it.facts, it.traces));
  const max = Math.max(1, ...vals);
  const x = (i) => (n <= 1 ? L + (W - L - R) / 2 : L + i * (W - L - R) / (n - 1));
  const y = (v) => H - B - (v / max) * (H - T - B);
  const base = H - B;
  const mk = (key) => items.map((it, i) => ({ x: x(i), y: y(it[key] || 0), v: it[key] || 0 }));
  const line = (pts) => pts.map((p, i) => `${i === 0 ? "M" : "L"}${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" ");
  const trafficPts = mk("traffic");
  const factsPts = mk("facts");
  const tracesPts = mk("traces");
  const totalPts = items.map((it, i) => ({ x: x(i), y: y(it.total || 0) }));
  const totalLine = line(totalPts);
  const areaPath = items.length
    ? `${totalLine} L${x(n - 1).toFixed(1)},${base} L${x(0).toFixed(1)},${base} Z`
    : "";
  const grid = [0, 0.25, 0.5, 0.75, 1].map((f) => ({ y: y(max * f), value: Math.round(max * f) }));
  const labels = items.map((it, i) => ({ x: x(i), text: it.label, show: i === 0 || i === n - 1 || i % 2 === 0 }));
  return {
    W, H, base, max, areaPath, grid, labels,
    trafficLine: line(trafficPts),
    factsLine: line(factsPts),
    tracesLine: line(tracesPts),
    totalLine,
    trafficPts, factsPts, tracesPts, totalPts,
    hasData: (timeline.value?.totals?.total || 0) > 0,
  };
});

const kpiCards = computed(() => {
  const st = stats.value || {};
  const tr = st.traffic || {};
  const hc = healthCounts.value;
  const domains = st.skill_domains || [];
  return [
    {
      id: "capability", no: "01", label: "能力矩阵", value: st.skills ?? skills.value.length, suffix: "项",
      sub: `覆盖 ${domains.length || 0} 个能力域 · 含通用规范`, ratio: 100, tone: "accent", go: "skills",
      bars: domains.slice(0, 7).map((d) => d.count || 0),
    },
    {
      id: "traffic", no: "02", label: "观测资产", value: tr.total ?? 0, suffix: "条",
      sub: `${tr.hosts ?? 0} 个主机 · ${Object.keys(tr.methods || {}).length} 类方法`, ratio: Math.min(100, tr.total || 0),
      tone: "sky", go: "traffic",
      bars: ["2xx", "3xx", "4xx", "5xx"].map((k) => (tr.status_classes || {})[k] || 0),
    },
    {
      id: "facts", no: "03", label: "事实沉淀", value: st.facts ?? 0, suffix: "项",
      sub: "带可信度、证据与尝试记录", ratio: Math.min(100, st.facts || 0), tone: "mint", go: "memory", bars: [],
    },
    {
      id: "traces", no: "04", label: "执行轨迹", value: st.traces ?? 0, suffix: "条",
      sub: "跨作业过程级观察可检索", ratio: Math.min(100, st.traces || 0), tone: "violet", go: "memory", bars: [],
    },
    {
      id: "resume", no: "05", label: "作业现场", value: st.resume ?? 0, suffix: "个",
      sub: `断点续跑 · 前沿队列 ${st.frontier ?? 0}`, ratio: Math.min(100, st.resume || 0), tone: "amber", go: "memory", bars: [],
    },
    {
      id: "health", no: "06", label: "就绪指数", value: readinessScore.value, suffix: "%",
      sub: `${hc.ok} 正常 · ${hc.warn} 提示 · ${hc.error} 异常`, ratio: readinessScore.value,
      tone: "rose", go: "doctor", bars: [],
    },
  ];
});

const displayedSkills = computed(() => (skillQuery.value.trim() ? skillHits.value : skills.value));
const currentSections = computed(() => doctrine.value?.sections?.[doctrineMode.value] || []);
const doctorStatusLabel = { ok: "正常", warn: "提示", error: "异常" };

const readinessChips = computed(() => [
  { label: "正常", value: healthCounts.value.ok, tone: "ok" },
  { label: "建议", value: healthCounts.value.warn, tone: "warn" },
  { label: "异常", value: healthCounts.value.error, tone: "danger" },
]);

/* ---------------- 数据加载 ---------------- */

async function loadTimeline() {
  try {
    const res = await api.wumiTimeline(14);
    timeline.value = res && res.ok ? res : { items: [], totals: { traffic: 0, facts: 0, traces: 0, total: 0 } };
  } catch { /* 保持空态 */ }
}

async function loadAll() {
  loading.value = true;
  loadError.value = "";
  try {
    const [st, dc, doc, sk] = await Promise.all([
      api.wumiStats().catch(() => null),
      api.wumiDoctor().catch(() => null),
      api.wumiDoctrine().catch(() => null),
      api.wumiSkills().catch(() => null),
    ]);
    stats.value = st;
    doctor.value = dc;
    doctrine.value = doc;
    skills.value = sk?.skills || [];
    await loadTimeline();
  } catch (e) {
    loadError.value = String(e.message || e);
  } finally {
    loading.value = false;
  }
}

async function refreshStats() {
  try { stats.value = await api.wumiStats(); } catch { /* 静默 */ }
  await loadTimeline();
}

async function runDoctor() {
  doctorLoading.value = true;
  try {
    doctor.value = await api.wumiDoctor();
    await refreshStats();
    toast("运行健康已同步");
  } catch (e) {
    toast(`同步未完成：${String(e.message || e).replace(/^\d+\s*/, "")}`);
  } finally {
    doctorLoading.value = false;
  }
}

function setTab(id) {
  tab.value = id;
  if (id === "traffic" && !trafficRows.value.length) loadRecentTraffic();
  if (id === "memory") loadMemory();
  if (id === "doctor" && !doctor.value) runDoctor();
}

async function handleChannel(ch) {
  if (ch.target === "settings") goSettings();
  else setTab("doctor");
}

/* ---------------- 能力图谱 ---------------- */

async function searchSkills() {
  const q = skillQuery.value.trim();
  if (!q) { skillHits.value = []; return; }
  skillSearching.value = true;
  try {
    const res = await api.wumiSkillSearch(q, 24);
    skillHits.value = res?.hits || [];
  } catch (e) {
    toast(`检索未完成：${String(e.message || e).replace(/^\d+\s*/, "")}`);
  } finally {
    skillSearching.value = false;
  }
}

async function openSkill(sk) {
  skillLoading.value = true;
  try {
    const res = await api.wumiSkill(sk.title || sk.name);
    if (res?.ok) {
      activeSkill.value = { name: sk.title || sk.name, description: sk.description, content: res.content || "" };
    } else {
      toast(res?.error || "能力详情暂不可用");
    }
  } catch (e) {
    toast(`读取未完成：${String(e.message || e).replace(/^\d+\s*/, "")}`);
  } finally {
    skillLoading.value = false;
  }
}

/* ---------------- 流量观测 ---------------- */

async function loadRecentTraffic() {
  trafficLoading.value = true;
  trafficSearched.value = false;
  try {
    const res = await api.wumiTrafficRecent({ limit: 40 });
    trafficRows.value = res?.exchanges || [];
  } catch (e) {
    toast(`观测数据加载未完成：${String(e.message || e).replace(/^\d+\s*/, "")}`);
  } finally {
    trafficLoading.value = false;
  }
}

async function searchTraffic() {
  const host = trafficHost.value.trim();
  if (!host) { toast("请输入用于检索的主机标识"); return; }
  trafficLoading.value = true;
  trafficSearched.value = true;
  try {
    const params = { host, limit: 30 };
    if (trafficBody.value.trim()) params.body_contains = trafficBody.value.trim();
    if (trafficMethod.value.trim()) params.method = trafficMethod.value.trim().toUpperCase();
    if (String(trafficStatus.value).trim()) params.status = Number(trafficStatus.value);
    const res = await api.wumiTrafficSearch(params);
    if (res?.ok === false) {
      toast(res.error || "检索条件未生效");
      trafficRows.value = [];
    } else {
      trafficRows.value = res?.exchanges || [];
    }
  } catch (e) {
    toast(`检索未完成：${String(e.message || e).replace(/^\d+\s*/, "")}`);
  } finally {
    trafficLoading.value = false;
  }
}

async function openExchange(row) {
  if (!row?.id) return;
  trafficDetailLoading.value = true;
  try {
    const res = await api.wumiTrafficGet(row.id);
    if (res?.ok) trafficSelected.value = res.exchange;
    else toast(res?.error || "未找到对应观测样本");
  } catch (e) {
    toast(`读取未完成：${String(e.message || e).replace(/^\d+\s*/, "")}`);
  } finally {
    trafficDetailLoading.value = false;
  }
}

/* ---------------- 记忆资产 ---------------- */

async function loadMemory() {
  memoryLoading.value = true;
  try {
    const [fa, tr, re, fr] = await Promise.all([
      api.wumiFacts({ query: factQuery.value.trim(), limit: 60 }).catch(() => null),
      api.wumiTraces({ query: traceQuery.value.trim(), limit: 40 }).catch(() => null),
      api.wumiResume(80).catch(() => null),
      api.wumiFrontier(100).catch(() => null),
    ]);
    facts.value = fa?.facts || [];
    traces.value = tr?.traces || [];
    resumeTurns.value = re?.turns || [];
    frontiers.value = fr?.frontiers || [];
  } finally {
    memoryLoading.value = false;
  }
}

async function searchFacts() {
  try {
    const res = await api.wumiFacts({ query: factQuery.value.trim(), limit: 60 });
    facts.value = res?.facts || [];
  } catch { /* 保持现状 */ }
}

async function searchTraces() {
  try {
    const res = await api.wumiTraces({ query: traceQuery.value.trim(), limit: 40 });
    traces.value = res?.traces || [];
  } catch { /* 保持现状 */ }
}

async function openResume(key) {
  try {
    const res = await api.wumiResumeGet(key);
    if (res?.ok) resumeDetail.value = { key, messages: res.turn?.messages || [], rounds: res.turn?.rounds || 0 };
    else toast(res?.error || "现场记录暂不可用");
  } catch (e) {
    toast(`读取未完成：${String(e.message || e).replace(/^\d+\s*/, "")}`);
  }
}

function closeResume() { resumeDetail.value = null; }

/* ---------------- 准则与校准 ---------------- */

function fillSample() {
  acceptJson.value = JSON.stringify(SAMPLE_FINDING, true, 2);
  acceptResult.value = null;
  acceptError.value = "";
}

async function runAcceptance() {
  acceptError.value = "";
  acceptResult.value = null;
  let data;
  try {
    data = JSON.parse(acceptJson.value || "{}");
  } catch (e) {
    acceptError.value = `结构解析失败：${e.message}`;
    return;
  }
  if (!data || typeof data !== "object" || Array.isArray(data)) {
    acceptError.value = "请提供一份完整的交付记录结构";
    return;
  }
  acceptBusy.value = true;
  try {
    acceptResult.value = await api.wumiAcceptanceCheck(data, acceptMode.value);
  } catch (e) {
    acceptError.value = String(e.message || e).replace(/^\d+\s*/, "");
  } finally {
    acceptBusy.value = false;
  }
}

async function copyFixedXss() {
  const text = doctrine.value?.fixed_xss_text || "";
  if (!text) return;
  try {
    await copyText(text);
    toast("验证文本已复制");
  } catch {
    toast("复制未成功，请手动选取文本");
  }
}

function goSettings() { router.push("/settings"); }
function goCreate() { router.push("/create"); }
function goPath(path) { router.push(path); }

const FUNCTION_ENTRIES = [
  { path: "/", label: "任务看板", sub: "任务编排与作业状态", icon: "▤" },
  { path: "/runtime-logs", label: "运行日志", sub: "实时观测与异常回溯", icon: "≋" },
  { path: "/vulns", label: "全局漏洞库", sub: "成果沉淀与交付视图", icon: "◈" },
  { path: "/intel", label: "线索库", sub: "可复用线索", icon: "◫" },
  { path: "/hard-targets", label: "未解决目标", sub: "未解决的目标", icon: "◆" },
  { path: "/settings", label: "系统配置", sub: "通道与运行参数", icon: "⚙" },
];

function confidenceLabel(c) {
  return { confirmed: "已确认", likely: "较可信", inferred: "推断中" }[c] || c || "—";
}
function confidenceClass(c) {
  return c === "confirmed" ? "ok" : c === "inferred" ? "warn" : "info";
}
function msgRoleLabel(r) {
  return { system: "系统", user: "用户", assistant: "模型", tool: "工具" }[r] || r;
}
function resumeMessages() {
  const msgs = resumeDetail.value?.messages || [];
  return msgs.slice(-10).map((m) => ({
    role: m.role || "",
    content: clip(typeof m.content === "string" ? m.content : pretty(m.content), 700),
  }));
}

watch(acceptMode, () => { acceptResult.value = null; acceptError.value = ""; });

onMounted(loadAll);
</script>

<template>
  <section class="view wumi-hub">
    <header class="page-head wumi-head">
      <div>
        <div class="wumi-eyebrow">WUMI 5.2 特别版</div>
        <h2>运行总览</h2>
        <p class="page-sub">任务、能力、流量、记录与运行状态的汇总。</p>
      </div>
      <div class="wumi-head-actions">
        <button @click="runDoctor" :disabled="doctorLoading">{{ doctorLoading ? "同步中…" : "同步健康" }}</button>
        <button class="primary" @click="goSettings">系统配置</button>
      </div>
    </header>

    <div v-if="loading" class="empty">正在加载…</div>
    <div v-else-if="loadError" class="empty">
      数据暂时未能加载：{{ loadError }}
      <span class="hint"><button @click="loadAll">重新同步</button></span>
    </div>

    <template v-else>
      <!-- ============ 指挥甲板 ============ -->
      <section class="wumi-deck">
        <div class="deck-main">
          <div class="deck-topline">
            <span class="deck-chip" :class="readinessTone"><i></i>{{ readinessLabel }}</span>
            <span class="deck-meta">WUMI 5.2 特别版 · 就绪度 {{ readinessScore }} / 100</span>
          </div>
          <h3>{{ readinessHeadline }}</h3>
          <p class="deck-hint">{{ readinessHint }}</p>
          <div class="deck-cta">
            <button v-if="!doctor?.llm?.configured" class="primary" @click="goSettings">前往配置</button>
            <button v-else @click="goCreate">新建任务</button>
            <button class="ghost" @click="setTab('doctor')">查看运行健康</button>
          </div>
          <div class="deck-channels">
            <button
              v-for="ch in channels"
              :key="ch.key"
              class="channel-card"
              :class="ch.state"
              @click="handleChannel(ch)"
            >
              <span class="ch-icon">{{ ch.icon }}</span>
              <span class="ch-main">
                <span class="ch-top"><b>{{ ch.label }}</b><em :class="ch.state">{{ ch.status }}</em></span>
                <small>{{ ch.detail }}</small>
              </span>
              <span class="ch-action">{{ ch.action }} →</span>
            </button>
          </div>
        </div>

        <div class="deck-score">
          <div class="score-ring">
            <svg viewBox="0 0 120 120" role="img" aria-label="就绪指数">
              <circle cx="60" cy="60" r="52" fill="none" stroke="var(--border-soft)" stroke-width="7" />
              <circle
                cx="60" cy="60" r="52" fill="none"
                stroke="var(--accent)" stroke-width="7" stroke-linecap="round"
                :stroke-dasharray="readinessRing.C.toFixed(2)"
                :stroke-dashoffset="(readinessRing.C * (1 - readinessScore / 100)).toFixed(2)"
                transform="rotate(-90 60 60)"
                class="score-progress"
              />
            </svg>
            <div class="score-center">
              <strong>{{ readinessScore }}</strong>
              <small>就绪度</small>
            </div>
          </div>
          <div class="score-caption">
            <b>{{ readinessLabel }}</b>
            <span>就绪度</span>
          </div>
          <div class="score-chips">
            <span v-for="c in readinessChips" :key="c.tone" class="mini-chip" :class="c.tone">
              <i></i>{{ c.label }} <b>{{ c.value }}</b>
            </span>
          </div>
        </div>
      </section>

      <!-- ============ 核心指标 ============ -->
      <section class="kpi-grid" aria-label="核心指标">
        <button
          v-for="k in kpiCards"
          :key="k.id"
          class="kpi-card"
          :class="'tone-' + k.tone"
          @click="setTab(k.go)"
        >
          <div class="kpi-head">
            <span class="kpi-no">{{ k.no }} / {{ k.label }}</span>
            <span class="kpi-arrow">↗</span>
          </div>
          <div class="kpi-value">
            <strong>{{ k.value }}</strong><small>{{ k.suffix }}</small>
          </div>
          <p class="kpi-sub">{{ k.sub }}</p>
          <div class="kpi-visual">
            <div v-if="k.bars && k.bars.length" class="kpi-bars">
              <i v-for="(b, i) in k.bars" :key="i" :style="{ height: `${Math.max(12, Math.min(100, (b / Math.max(1, ...k.bars)) * 100))}%` }"></i>
            </div>
            <div class="kpi-track"><span :style="{ width: `${Math.max(4, Math.min(100, k.ratio))}%` }"></span></div>
          </div>
        </button>
      </section>

      <!-- ============ 标签页 ============ -->
      <nav class="wumi-tabs" role="tablist" aria-label="页面分区">
        <button
          v-for="t in TABS"
          :key="t.id"
          role="tab"
          :aria-selected="tab === t.id"
          :class="{ active: tab === t.id }"
          @click="setTab(t.id)"
        >
          <i>{{ t.no }}</i><span>{{ t.label }}</span>
        </button>
      </nav>

      <!-- ============ 态势总览 ============ -->
      <div v-if="tab === 'overview'" class="wumi-pane">
        <div class="viz-grid">
          <!-- 行动脉络 -->
          <section class="wumi-card viz-card span-8">
            <div class="wc-head">
              <div>
                <span class="wc-kicker">ACTIVITY STREAM · LAST 14 DAYS</span>
                <h3>活动趋势</h3>
              </div>
              <div class="chart-legend">
                <span><i class="lg traffic"></i>流量 {{ timeline?.totals?.traffic ?? 0 }}</span>
                <span><i class="lg facts"></i>事实 {{ timeline?.totals?.facts ?? 0 }}</span>
                <span><i class="lg traces"></i>轨迹 {{ timeline?.totals?.traces ?? 0 }}</span>
              </div>
            </div>
            <div class="timeline-wrap">
              <svg class="timeline-svg" :viewBox="`0 0 ${timelineChart.W} ${timelineChart.H}`" role="img" aria-label="近十四日活跃度趋势">
                <g class="grid-lines">
                  <g v-for="(g, i) in timelineChart.grid" :key="i">
                    <line :x1="26" :x2="timelineChart.W - 18" :y1="g.y" :y2="g.y" />
                    <text x="22" :y="g.y + 3" text-anchor="end">{{ g.value }}</text>
                  </g>
                </g>
                <path v-if="timelineChart.areaPath" :d="timelineChart.areaPath" class="area-fill" />
                <path v-if="timelineChart.hasData" :d="timelineChart.trafficLine" class="line traffic" />
                <path v-if="timelineChart.hasData" :d="timelineChart.factsLine" class="line facts" />
                <path v-if="timelineChart.hasData" :d="timelineChart.tracesLine" class="line traces" />
                <g v-if="timelineChart.hasData">
                  <circle v-for="(p, i) in timelineChart.trafficPts" :key="'t' + i" :cx="p.x" :cy="p.y" r="2.4" class="dot traffic" />
                  <circle v-for="(p, i) in timelineChart.factsPts" :key="'f' + i" :cx="p.x" :cy="p.y" r="2.2" class="dot facts" />
                  <circle v-for="(p, i) in timelineChart.tracesPts" :key="'r' + i" :cx="p.x" :cy="p.y" r="2.2" class="dot traces" />
                </g>
                <g class="axis-labels">
                  <template v-for="(l, i) in timelineChart.labels" :key="i">
                    <text v-if="l.show" :x="l.x" :y="timelineChart.H - 8" text-anchor="middle">{{ l.text }}</text>
                  </template>
                </g>
              </svg>
              <div v-if="!timelineChart.hasData" class="chart-empty">
                <span>暂无活动数据</span>
                <small>创建任务后，流量、事实与轨迹将按日实时绘制于此</small>
              </div>
            </div>
            <div class="viz-foot">
              <span>统计周期：近 14 日</span>
              <span>累计活动 <b>{{ timeline?.totals?.total ?? 0 }}</b> 条</span>
            </div>
          </section>

          <!-- 能力覆盖矩阵 -->
          <section class="wumi-card viz-card span-4">
            <div class="wc-head">
              <div>
                <span class="wc-kicker">CAPABILITY MATRIX</span>
                <h3>能力分布</h3>
              </div>
              <button class="link-btn" @click="setTab('skills')">查看能力 →</button>
            </div>
            <div class="domain-bars">
              <div v-for="(d, i) in skillDomains" :key="d.name" class="domain-row">
                <div class="domain-top">
                  <span>{{ d.name }}</span>
                  <b>{{ d.count }}</b>
                </div>
                <div class="domain-track">
                  <i :class="'tone-' + PALETTE[i % PALETTE.length]" :style="{ width: `${Math.max(6, (d.count / domainMax) * 100)}%` }"></i>
                </div>
              </div>
            </div>
            <div class="viz-foot">
              <span>专项能力 <b>{{ stats?.skills ?? skills.length }}</b> 项</span>
              <span>覆盖 <b>{{ skillDomains.length }}</b> 个能力域</span>
            </div>
          </section>

          <!-- 运行健康 -->
          <section class="wumi-card viz-card span-4">
            <div class="wc-head">
              <div>
                <span class="wc-kicker">SYSTEM HEALTH</span>
                <h3>运行健康</h3>
              </div>
              <button class="link-btn" @click="setTab('doctor')">查看详情 →</button>
            </div>
            <div class="health-body">
              <div class="donut">
                <svg viewBox="0 0 100 100" role="img" aria-label="运行健康分布">
                  <circle cx="50" cy="50" r="42" fill="none" stroke="var(--border-soft)" stroke-width="8" />
                  <circle
                    v-for="seg in healthDonut.segments"
                    :key="seg.key"
                    cx="50" cy="50" r="42" fill="none"
                    :stroke="seg.color" stroke-width="8"
                    :stroke-dasharray="seg.dash"
                    :stroke-dashoffset="seg.offset"
                    transform="rotate(-90 50 50)"
                  />
                </svg>
                <div class="donut-center">
                  <strong>{{ healthPercent.ok }}<small>%</small></strong>
                  <span>健康度</span>
                </div>
              </div>
              <div class="health-list">
                <div v-for="seg in healthDonut.segments" :key="seg.key" class="health-row">
                  <span class="hr-dot" :style="{ background: seg.color }"></span>
                  <span class="hr-label">{{ seg.label }}</span>
                  <b>{{ seg.value }}</b>
                  <small>{{ seg.percent }}%</small>
                </div>
              </div>
            </div>
            <div class="viz-foot">
              <span>探针 <b>{{ healthCounts.total }}</b> 项</span>
              <span>模型通道 <b>{{ doctor?.llm?.configured ? "已接入" : "待接入" }}</b></span>
            </div>
          </section>

          <!-- 准则体系覆盖 -->
          <section class="wumi-card viz-card span-4">
            <div class="wc-head">
              <div>
                <span class="wc-kicker">DOCTRINE COVERAGE</span>
                <h3>规则覆盖</h3>
              </div>
              <button class="link-btn" @click="setTab('doctrine')">查看规则 →</button>
            </div>
            <div class="doctrine-bars">
              <div v-for="m in doctrineMetrics" :key="m.key" class="doc-metric">
                <div class="dm-top">
                  <span>{{ m.label }}</span>
                  <b>{{ m.items }} <small>条规则 · {{ m.sections }} 章</small></b>
                </div>
                <div class="dm-track">
                  <i :class="'tone-' + m.tone" :style="{ width: `${Math.max(8, (m.items / doctrineItemMax) * 100)}%` }"></i>
                </div>
              </div>
            </div>
            <div class="viz-foot">
              <span>适用模式：<b>教育 / 企业</b></span>
              <span>版本 <b>{{ doctrine?.version || stats?.doctrine_version || "5.2-special" }}</b></span>
            </div>
          </section>

          <!-- 作战流水线 -->
          <section class="wumi-card viz-card span-4">
            <div class="wc-head">
              <div>
                <span class="wc-kicker">WORKFLOW</span>
                <h3>工作流程</h3>
              </div>
            </div>
            <div class="pipeline">
              <div class="pipe-step">
                <span>01</span><div><b>目标接入</b><small>手动清单 · 测绘引擎 · 单站协作</small></div>
              </div>
              <div class="pipe-step">
                <span>02</span><div><b>智能实证</b><small>接口侦察 · 能力路由 · 真实请求取证</small></div>
              </div>
              <div class="pipe-step">
                <span>03</span><div><b>复核</b><small>漏报识别 · 双模式规则校验</small></div>
              </div>
              <div class="pipe-step">
                <span>04</span><div><b>交付沉淀</b><small>证据闭环 · 报告校验 · 能力回流</small></div>
              </div>
            </div>
            <div class="viz-foot">
              <span>观测自动入库 · 现场按轮留存 · 事实跨作业复用</span>
            </div>
          </section>
        </div>

        <!-- 功能矩阵：保留全部真实业务屏并直达 -->
        <section class="wumi-card function-matrix">
          <div class="wc-head">
            <div>
              <span class="wc-kicker">OPERATIONAL SCREENS · FULL ACCESS</span>
              <h3>功能矩阵</h3>
            </div>
            <span class="fm-note">完整功能入口</span>
          </div>
          <div class="fm-grid">
            <button v-for="e in FUNCTION_ENTRIES" :key="e.path" class="fm-item" @click="goPath(e.path)">
              <span class="fm-icon">{{ e.icon }}</span>
              <span class="fm-main">
                <b>{{ e.label }}</b>
                <small>{{ e.sub }}</small>
              </span>
              <span class="fm-arrow">→</span>
            </button>
          </div>
        </section>
      </div>

      <!-- ============ 能力图谱 ============ -->
      <div v-else-if="tab === 'skills'" class="wumi-pane">
        <div class="wumi-toolbar">
          <input
            v-model="skillQuery"
            type="search"
            placeholder="搜索能力：注入 / 认证 / 接口 / 逻辑 / 通用规范…"
            @keyup.enter="searchSkills"
          />
          <button class="primary" @click="searchSkills" :disabled="skillSearching">{{ skillSearching ? "检索中…" : "检索" }}</button>
          <button v-if="skillQuery" @click="skillQuery = ''; skillHits = []">重置</button>
          <span class="toolbar-meta">当前呈现 {{ displayedSkills.length }} 项</span>
        </div>
        <div class="wumi-skills-layout">
          <div class="skill-list" :class="{ dim: skillLoading }">
            <button
              v-for="(sk, i) in displayedSkills"
              :key="sk.title || sk.name"
              class="skill-row"
              :class="{ active: activeSkill?.name === (sk.title || sk.name) }"
              @click="openSkill(sk)"
            >
              <span class="skill-index">{{ String(i + 1).padStart(2, "0") }}</span>
              <span class="skill-main">
                <b>{{ sk.title || sk.name }}</b>
                <small>{{ sk.description || "能力摘要待补充" }}</small>
              </span>
            </button>
            <div v-if="!displayedSkills.length" class="empty sm">暂无匹配的能力项</div>
          </div>
          <section class="skill-detail wumi-card">
            <template v-if="activeSkill">
              <div class="wc-head">
                <div>
                  <span class="wc-kicker">CAPABILITY PLAYBOOK</span>
                  <h3>{{ activeSkill.name }}</h3>
                </div>
                <button class="link-btn" @click="activeSkill = null">收起 ×</button>
              </div>
              <p class="skill-desc">{{ activeSkill.description }}</p>
              <pre class="skill-body">{{ activeSkill.content }}</pre>
            </template>
            <div v-else class="empty sm">
              从左侧选择一项能力，查看完整说明。
              <span class="hint">需要统一规则时，可优先查看通用规范。</span>
            </div>
          </section>
        </div>
      </div>

      <!-- ============ 流量观测 ============ -->
      <div v-else-if="tab === 'traffic'" class="wumi-pane">
        <form class="wumi-traffic-form" @submit.prevent="searchTraffic">
          <label>主机标识 <span class="req">必填</span>
            <input v-model="trafficHost" placeholder="example.edu.cn" />
          </label>
          <label>正文特征
            <input v-model="trafficBody" placeholder="≥3 字符，如 token / idCard" />
          </label>
          <label>方法
            <select v-model="trafficMethod">
              <option value="">全部</option>
              <option value="GET">GET</option>
              <option value="POST">POST</option>
              <option value="PUT">PUT</option>
              <option value="DELETE">DELETE</option>
              <option value="PATCH">PATCH</option>
            </select>
          </label>
          <label>状态码
            <input v-model="trafficStatus" type="number" placeholder="如 200" />
          </label>
          <div class="form-actions">
            <button type="submit" class="primary" :disabled="trafficLoading">{{ trafficLoading ? "检索中…" : "检索观测" }}</button>
            <button type="button" @click="loadRecentTraffic" :disabled="trafficLoading">最近样本</button>
          </div>
        </form>

        <div class="wumi-traffic-layout">
          <div class="traffic-list">
            <div class="list-caption">{{ trafficSearched ? "检索结果" : "最近汇入" }} · {{ trafficRows.length }} 条</div>
            <button
              v-for="row in trafficRows"
              :key="row.id"
              class="traffic-row"
              :class="{ active: trafficSelected?.id === row.id }"
              @click="openExchange(row)"
            >
              <span class="tr-method" :class="row.method">{{ row.method }}</span>
              <span class="tr-status" :class="{ bad: row.status >= 400, ok: row.status >= 200 && row.status < 300 }">{{ row.status ?? "—" }}</span>
              <span class="tr-main">
                <b>{{ row.host }}</b>
                <small>{{ row.path || "/" }}</small>
              </span>
              <span class="tr-meta">
                <time>{{ fmtTime(row.ts) }}</time>
                <small>{{ row.req_len ?? 0 }}B → {{ row.resp_len ?? 0 }}B</small>
              </span>
            </button>
            <div v-if="!trafficRows.length && !trafficLoading" class="empty sm">
              尚无观测样本汇入
              <span class="hint">执行侦察或验证请求后，观测数据会自动沉淀于此。</span>
            </div>
          </div>

          <section class="traffic-detail wumi-card">
            <template v-if="trafficSelected">
              <div class="wc-head">
                <div>
                  <span class="wc-kicker">{{ trafficSelected.method }} · HTTP {{ trafficSelected.status }}</span>
                  <h3 class="break">{{ trafficSelected.url }}</h3>
                </div>
                <button class="link-btn" @click="trafficSelected = null">收起 ×</button>
              </div>
              <div class="td-meta-grid">
                <div><span>主机</span><b>{{ trafficSelected.host }}</b></div>
                <div><span>时间</span><b>{{ fmtTime(trafficSelected.ts) }}</b></div>
                <div><span>请求体量</span><b>{{ trafficSelected.req_len }} B</b></div>
                <div><span>响应体量</span><b>{{ trafficSelected.resp_len }} B</b></div>
              </div>
              <details open>
                <summary>请求原始报文</summary>
                <pre>{{ trafficSelected.req_head || "—" }}</pre>
                <pre>{{ trafficSelected.req_body || "（空）" }}</pre>
              </details>
              <details open>
                <summary>响应原始报文</summary>
                <pre>{{ trafficSelected.resp_head || "—" }}</pre>
                <pre>{{ trafficSelected.resp_body || "（空）" }}</pre>
              </details>
              <p v-if="trafficSelected.req_blob || trafficSelected.resp_blob" class="blob-hint">
                大体积正文已归档：{{ trafficSelected.req_blob || trafficSelected.resp_blob }}（支持分段读取）
              </p>
            </template>
            <div v-else class="empty sm">
              {{ trafficDetailLoading ? "正在读取报文…" : "选择左侧样本，查看完整请求与响应报文。" }}
            </div>
          </section>
        </div>
      </div>

      <!-- ============ 记忆资产 ============ -->
      <div v-else-if="tab === 'memory'" class="wumi-pane">
        <div class="wumi-subtabs">
          <button v-for="m in MEMORY_TABS" :key="m.id" :class="{ active: memoryTab === m.id }" @click="memoryTab = m.id">
            {{ m.label }}
          </button>
          <button class="refresh-btn" @click="loadMemory" :disabled="memoryLoading">{{ memoryLoading ? "刷新中…" : "刷新" }}</button>
        </div>

        <template v-if="memoryTab === 'facts'">
          <div class="wumi-toolbar">
            <input v-model="factQuery" type="search" placeholder="检索事实、证据或尝试记录" @keyup.enter="searchFacts" />
            <button @click="searchFacts">检索</button>
          </div>
          <div class="fact-grid">
            <article v-for="f in facts" :key="f.id" class="fact-card wumi-card">
              <div class="fc-head">
                <span class="conf-badge" :class="confidenceClass(f.confidence)">{{ confidenceLabel(f.confidence) }}</span>
                <time>{{ fmtTime(f.created_at) }}</time>
              </div>
              <p class="fc-fact">{{ f.fact }}</p>
              <p v-if="f.evidence" class="fc-ev"><b>证据</b>{{ f.evidence }}</p>
              <p v-if="f.attempts" class="fc-attempts"><b>尝试</b>{{ f.attempts }}</p>
              <div class="fc-foot">作业 {{ clip(f.task_id, 12) || "—" }} · 目标 {{ clip(f.target_id, 12) || "—" }}</div>
            </article>
          </div>
          <div v-if="!facts.length && !memoryLoading" class="empty sm">
            暂无事实沉淀
            <span class="hint">作业过程中形成的关键结论会实时写入，并在后续作业中复用。</span>
          </div>
        </template>

        <template v-else-if="memoryTab === 'traces'">
          <div class="wumi-toolbar">
            <input v-model="traceQuery" type="search" placeholder="检索工具调用、参数、结果或异常" @keyup.enter="searchTraces" />
            <button @click="searchTraces">检索</button>
          </div>
          <div class="trace-list">
            <details v-for="t in traces" :key="t.id" class="trace-row wumi-card">
              <summary>
                <span class="trace-round">R{{ t.round }}</span>
                <b>{{ t.tool }}</b>
                <span class="trace-args">{{ clip(t.args, 140) }}</span>
                <time>{{ fmtTime(t.created_at) }}</time>
              </summary>
              <div class="trace-body">
                <div><span class="wc-kicker">ARGS</span><pre>{{ pretty(t.args) }}</pre></div>
                <div><span class="wc-kicker">RESULT</span><pre>{{ pretty(t.result) }}</pre></div>
              </div>
            </details>
          </div>
          <div v-if="!traces.length && !memoryLoading" class="empty sm">暂无执行轨迹沉淀</div>
        </template>

        <template v-else-if="memoryTab === 'resume'">
          <div class="resume-list">
            <button v-for="r in resumeTurns" :key="r.key" class="resume-row wumi-card" @click="openResume(r.key)">
              <div>
                <span class="wc-kicker">TRUE RESUME · LIVE CONTEXT</span>
                <b class="break">{{ r.key }}</b>
                <small>轮次 {{ r.rounds }} · 上下文 {{ r.messages_bytes }} B · {{ fmtTime(r.updated_at) }}</small>
              </div>
              <span class="link-btn">查看现场 →</span>
            </button>
          </div>
          <div v-if="!resumeTurns.length && !memoryLoading" class="empty sm">
            暂无续跑现场
            <span class="hint">作业每轮会结构化留存上下文；中断重派时原样接续，正常收尾后自动归仓。</span>
          </div>
          <section v-if="resumeDetail" class="wumi-card resume-detail">
            <div class="wc-head">
              <div>
                <span class="wc-kicker">RESUME CONTEXT · ROUNDS {{ resumeDetail.rounds }}</span>
                <h3 class="break">{{ resumeDetail.key }}</h3>
              </div>
              <button class="link-btn" @click="closeResume">收起 ×</button>
            </div>
            <div class="resume-msgs">
              <div v-for="(m, i) in resumeMessages()" :key="i" class="resume-msg" :class="m.role">
                <span>{{ msgRoleLabel(m.role) }}</span>
                <pre>{{ m.content || "（空）" }}</pre>
              </div>
            </div>
          </section>
        </template>

        <template v-else>
          <div class="frontier-list">
            <article v-for="f in frontiers" :key="f.target_id" class="wumi-card frontier-row">
              <div>
                <span class="wc-kicker">FRONTIER QUEUE</span>
                <b class="break">{{ f.target_id }}</b>
              </div>
              <div class="frontier-nums">
                <span><b>{{ f.rounds }}</b><small>续测轮次</small></span>
                <span><b>{{ f.last_untested }}</b><small>待测前沿</small></span>
                <time>{{ fmtTime(f.updated_at) }}</time>
              </div>
            </article>
          </div>
          <div v-if="!frontiers.length && !memoryLoading" class="empty sm">暂无前沿队列记录</div>
        </template>
      </div>

      <!-- ============ 准则体系 ============ -->
      <div v-else-if="tab === 'doctrine'" class="wumi-pane">
        <div class="wumi-modes">
          <button v-for="m in DOCTRINE_MODES" :key="m.id" :class="{ active: doctrineMode === m.id }" @click="doctrineMode = m.id">
            {{ m.label }}
          </button>
        </div>

        <section v-if="doctrineMode === 'edusrc'" class="wumi-xss-banner wumi-card">
          <div>
            <span class="wc-kicker">STORED XSS · UNIFIED VERIFICATION TEXT</span>
            <code>{{ doctrine?.fixed_xss_text }}</code>
          </div>
          <button @click="copyFixedXss">复制验证文本</button>
        </section>

        <div class="doctrine-grid">
          <section v-for="sec in currentSections" :key="sec.id" class="wumi-card doctrine-card">
            <div class="wc-head">
              <div>
                <span class="wc-kicker">{{ sec.id.toUpperCase() }}</span>
                <h3>{{ sec.title }}</h3>
              </div>
            </div>
            <ul class="wumi-bullet">
              <li v-for="(it, i) in sec.items" :key="i">{{ it }}</li>
            </ul>
          </section>
        </div>

        <section class="wumi-card acceptance-box">
          <div class="wc-head">
            <div>
              <span class="wc-kicker">DELIVERY ASSURANCE · LOCAL VALIDATOR</span>
              <h3>交付前自检</h3>
            </div>
            <div class="accept-actions">
              <select v-model="acceptMode">
                <option value="edusrc">教育模式</option>
                <option value="enterprise">企业模式</option>
              </select>
              <button @click="fillSample">载入示例</button>
              <button class="primary" @click="runAcceptance" :disabled="acceptBusy">{{ acceptBusy ? "校验中…" : "运行校验" }}</button>
            </div>
          </div>
          <p class="field-note">
            与作业侧本地验收器同源：从证据闭环、规则一致性、完整性到生产红线，一次性给出校验建议。
          </p>
          <textarea v-model="acceptJson" rows="10" spellcheck="false" placeholder="粘贴交付记录结构化文本"></textarea>
          <div v-if="acceptError" class="accept-error">{{ acceptError }}</div>
          <div v-if="acceptResult" class="accept-result">
            <div class="ar-head">
              <span class="ar-badge" :class="acceptResult.ok ? 'ok' : 'bad'">{{ acceptResult.ok ? "校验通过" : `待修正 · ${acceptResult.blockers?.length || 0} 项` }}</span>
              <span class="ar-mode">{{ acceptResult.mode === "enterprise" ? "企业模式" : "教育模式" }}</span>
              <small>{{ acceptResult.doctrine_version }}</small>
            </div>
            <div v-if="acceptResult.blockers?.length" class="ar-group bad">
              <b>需要补充的事项</b>
              <ul><li v-for="(b, i) in acceptResult.blockers" :key="i">{{ b }}</li></ul>
            </div>
            <div v-if="acceptResult.warnings?.length" class="ar-group warn">
              <b>观察项</b>
              <ul><li v-for="(w, i) in acceptResult.warnings" :key="i">{{ w }}</li></ul>
            </div>
            <div v-if="acceptResult.next_steps?.length" class="ar-group">
              <b>推荐动作</b>
              <ol><li v-for="(s, i) in acceptResult.next_steps" :key="i">{{ s }}</li></ol>
            </div>
            <details class="ar-checks">
              <summary>校验明细（{{ acceptResult.checks?.length || 0 }}）</summary>
              <ul>
                <li v-for="c in acceptResult.checks" :key="c.id" :class="c.passed ? 'pass' : c.level">
                  <span>{{ c.passed ? "✓" : "·" }}</span>{{ c.message }}
                </li>
              </ul>
            </details>
          </div>
        </section>
      </div>

      <!-- ============ 运行健康 ============ -->
      <div v-else-if="tab === 'doctor'" class="wumi-pane">
        <div class="wumi-grid two">
          <section class="wumi-card">
            <div class="wc-head">
              <div>
                <span class="wc-kicker">RUNTIME ENVIRONMENT</span>
                <h3>运行环境</h3>
              </div>
              <button class="link-btn" @click="runDoctor" :disabled="doctorLoading">{{ doctorLoading ? "同步中…" : "同步健康" }}</button>
            </div>
            <div class="kv-grid" v-if="doctor">
              <div><span>Python</span><b>{{ doctor.python }}</b></div>
              <div><span>平台</span><b>{{ clip(doctor.platform, 46) }}</b></div>
              <div><span>版本</span><b>WUMI {{ doctor.version }} {{ doctor.edition }}</b></div>
              <div><span>规则版本</span><b>{{ doctor.doctrine_version }}</b></div>
              <div><span>能力资产</span><b>{{ doctor.skills?.count }} 项</b></div>
              <div><span>界面资源</span><b>{{ doctor.frontend_built ? "已就绪" : "待构建" }}</b></div>
            </div>
            <details v-if="doctor?.deps?.versions" class="doctor-details">
              <summary>依赖组件</summary>
              <div class="dep-chips">
                <span v-for="(v, k) in doctor.deps.versions" :key="k" class="dep-chip">{{ k }} <b>{{ v }}</b></span>
              </div>
            </details>
            <details v-if="doctor?.paths" class="doctor-details">
              <summary>数据与日志路径</summary>
              <pre>{{ pretty(doctor.paths) }}</pre>
            </details>
          </section>

          <section class="wumi-card">
            <div class="wc-head">
              <div>
                <span class="wc-kicker">CHANNELS</span>
                <h3>通道配置</h3>
              </div>
              <button class="link-btn" @click="goSettings">系统配置 →</button>
            </div>
            <div class="channel-list" v-if="doctor">
              <div class="channel-row" :class="doctor.llm?.configured ? 'ok' : 'warn'">
                <span class="channel-dot"></span>
                <div>
                  <b>模型通道 · {{ doctor.llm?.configured ? "已接入" : "待接入" }}</b>
                  <small>{{ doctor.llm?.configured ? `${doctor.llm.base_url} / ${doctor.llm.model}` : "未配置（在「系统配置」中填写）" }}</small>
                </div>
              </div>
              <div class="channel-row" :class="doctor.fofa?.configured ? 'ok' : 'warn'">
                <span class="channel-dot"></span>
                <div>
                  <b>测绘通道 · {{ doctor.fofa?.configured ? "已接入" : "可选" }}</b>
                  <small>{{ doctor.fofa?.configured ? doctor.fofa.base_url : "手动清单与单站协作可直接使用" }}</small>
                </div>
              </div>
              <div class="channel-row" :class="doctor.proxy?.configured ? 'ok' : 'warn'">
                <span class="channel-dot"></span>
                <div>
                  <b>出口策略 · {{ doctor.proxy?.configured ? "代理出口" : "直连出口" }}</b>
                  <small v-if="doctor.proxy?.configured">{{ doctor.proxy.proxy }} · 绕过 {{ (doctor.proxy.bypass || []).join(", ") }}</small>
                  <small v-else>需要反溯源时，配置主动代理环境变量即可一键切换</small>
                </div>
              </div>
            </div>
          </section>
        </div>

        <section class="wumi-card doctor-checks">
          <div class="wc-head">
            <div>
              <span class="wc-kicker">HEALTH PROBES</span>
              <h3>健康探针</h3>
            </div>
            <span class="doctor-summary" :class="{ bad: errorsCount }">
              {{ errorsCount ? `${errorsCount} 项待处理` : "运行平稳" }} · {{ warningsCount }} 项提示
            </span>
          </div>
          <div class="check-list">
            <div v-for="(c, i) in (doctor?.checks || [])" :key="i" class="check-row" :class="c.status">
              <span class="check-pill">{{ doctorStatusLabel[c.status] || c.status }}</span>
              <b>{{ c.name }}</b>
              <span class="check-detail">{{ c.detail }}</span>
            </div>
          </div>
        </section>
      </div>
    </template>

    <div v-if="toastMsg" class="toast app-toast">{{ toastMsg }}</div>
  </section>
</template>

<style scoped>
.wumi-hub { max-width: 1320px; margin: 0 auto; position: relative; isolation: isolate; }
.wumi-hub::before {
  content: ""; position: absolute; inset: -26px 0 auto; height: 560px; z-index: -1;
  pointer-events: none; filter: blur(10px); opacity: .95;
  background:
    radial-gradient(46% 52% at 18% 4%, color-mix(in oklch, var(--accent) 10%, transparent), transparent 72%),
    radial-gradient(38% 44% at 86% 0%, color-mix(in oklch, var(--warn) 6%, transparent), transparent 74%);
}
.wumi-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 18px; flex-wrap: wrap; }
.wumi-eyebrow, .wc-kicker, .kpi-no, .deck-meta {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 10px; letter-spacing: .16em; text-transform: uppercase; color: var(--faint);
}
.wumi-eyebrow { margin-bottom: 5px; }
.wumi-head-actions { display: flex; gap: 8px; flex-wrap: wrap; }

/* ---------- 指挥甲板 ---------- */
.wumi-deck {
  display: grid; grid-template-columns: minmax(0, 1.65fr) minmax(250px, .72fr);
  gap: 0; margin-bottom: 14px;
  border: 1px solid var(--border); border-radius: 14px; overflow: hidden;
  background:
    radial-gradient(circle at 88% -10%, var(--accent-bg), transparent 40%),
    var(--surface);
  box-shadow: inset 0 1px 0 color-mix(in oklch, var(--ink) 5%, transparent), var(--shadow);
}
.deck-main { padding: 22px 24px 20px; min-width: 0; }
.deck-topline { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; margin-bottom: 12px; }
.deck-chip {
  display: inline-flex; align-items: center; gap: 7px;
  padding: 4px 10px; border-radius: 999px; font-size: 11.5px; font-weight: 600;
  border: 1px solid var(--border-soft); background: var(--nav); color: var(--muted);
}
.deck-chip i { width: 6px; height: 6px; border-radius: 50%; background: currentColor; }
.deck-chip.ok { color: var(--ok); background: var(--ok-bg); border-color: transparent; }
.deck-chip.accent { color: var(--accent-ink); background: var(--accent-bg); border-color: transparent; }
.deck-chip.warn { color: var(--warn); background: var(--warn-bg); border-color: transparent; }
.deck-main h3 { margin: 0 0 7px; font-size: clamp(1.35rem, 1.2rem + .5vw, 1.7rem); letter-spacing: -.02em; font-weight: 650; }
.deck-hint { margin: 0; color: var(--muted); font-size: 12.5px; line-height: 1.65; max-width: 640px; }
.deck-cta { display: flex; gap: 8px; flex-wrap: wrap; margin: 14px 0 18px; }
.deck-cta .ghost { background: transparent; }

.deck-channels { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 9px; }
.channel-card {
  display: grid; grid-template-columns: 28px 1fr; grid-template-rows: auto auto; gap: 2px 9px;
  text-align: left; padding: 10px 11px; border-radius: 10px;
  border: 1px solid var(--border-soft); background: color-mix(in oklch, var(--nav) 78%, transparent);
  position: relative; min-width: 0;
}
.channel-card:hover { border-color: var(--faint); background: var(--surface-2); }
.ch-icon { grid-row: 1 / 3; align-self: center; font-size: 16px; color: var(--muted); text-align: center; }
.ch-main { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.ch-top { display: flex; align-items: center; gap: 6px; }
.ch-top b { font-size: 12px; }
.ch-top em { font-style: normal; font-size: 10px; padding: 1px 6px; border-radius: 999px; }
.ch-top em.online { color: var(--ok); background: var(--ok-bg); }
.ch-top em.standby { color: var(--warn); background: var(--warn-bg); }
.ch-main small { color: var(--faint); font-size: 10.5px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.ch-action { grid-column: 1 / 3; margin-top: 5px; color: var(--accent-ink); font-size: 10.5px; font-weight: 600; }

.deck-score {
  padding: 20px 18px; border-left: 1px solid var(--border-soft);
  display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 8px;
  background: color-mix(in oklch, var(--nav) 55%, transparent);
}
.score-ring { position: relative; width: 142px; height: 142px; }
.score-ring svg { width: 100%; height: 100%; display: block; }
.score-progress { transition: stroke-dashoffset .9s cubic-bezier(.22,1,.36,1); }
.score-center { position: absolute; inset: 0; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 1px; }
.score-center strong { font-size: 2.15rem; line-height: 1; font-weight: 700; letter-spacing: -.03em; }
.score-center small { font-size: 8.5px; letter-spacing: .16em; color: var(--faint); font-family: ui-monospace, monospace; }
.score-caption { text-align: center; display: flex; flex-direction: column; gap: 2px; }
.score-caption b { font-size: 12.5px; }
.score-caption span { color: var(--faint); font-size: 11px; }
.score-chips { display: flex; gap: 5px; flex-wrap: wrap; justify-content: center; margin-top: 2px; }
.mini-chip { display: inline-flex; align-items: center; gap: 4px; font-size: 10px; color: var(--muted); padding: 2px 7px; border-radius: 999px; background: var(--surface-2); border: 1px solid var(--border-soft); }
.mini-chip i { width: 5px; height: 5px; border-radius: 50%; background: var(--faint); }
.mini-chip.ok i { background: var(--ok); }
.mini-chip.warn i { background: var(--warn); }
.mini-chip.danger i { background: var(--danger); }
.mini-chip b { color: var(--ink); font-weight: 600; }

/* ---------- 色相只作为极轻的语义提示，不做大面积高亮色块 ---------- */
.tone-accent { --tone-color: var(--accent); }
.tone-sky { --tone-color: var(--info); }
.tone-mint { --tone-color: var(--ok); }
.tone-amber { --tone-color: var(--warn); }
.tone-violet { --tone-color: oklch(68% .16 300); }
.tone-rose { --tone-color: oklch(68% .17 20); }

/* ---------- KPI ---------- */
.kpi-grid { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 10px; margin-bottom: 14px; }
.kpi-card {
  --tone-color: var(--accent);
  display: flex; flex-direction: column; gap: 4px; text-align: left;
  padding: 13px 14px 12px; border-radius: 12px; border: 1px solid var(--border);
  background: linear-gradient(180deg, color-mix(in oklch, var(--surface) 93%, var(--tone-color)), var(--surface) 58%);
  min-height: 136px; position: relative; overflow: hidden;
  box-shadow: inset 0 1px 0 color-mix(in oklch, var(--tone-color) 14%, transparent), var(--shadow);
  transition: border-color .16s, background-color .16s, transform .16s, box-shadow .16s;
}
.kpi-card::before {
  content: ""; position: absolute; inset: 0 0 auto 0; height: 1.5px;
  background: linear-gradient(90deg, var(--tone-color), color-mix(in oklch, var(--tone-color) 30%, transparent) 58%, transparent);
  opacity: .5;
}
.kpi-card:hover {
  border-color: color-mix(in oklch, var(--tone-color) 38%, var(--border));
  transform: translateY(-2px);
  box-shadow: inset 0 1px 0 color-mix(in oklch, var(--tone-color) 18%, transparent), var(--shadow-lg);
}
.kpi-head { display: flex; justify-content: space-between; align-items: center; gap: 6px; width: 100%; }
.kpi-arrow { color: var(--faint); font-size: 11px; opacity: .7; }
.kpi-no::before {
  content: ""; display: inline-block; width: 5px; height: 5px; border-radius: 50%;
  background: var(--tone-color); opacity: .8; margin-right: 6px; vertical-align: 1px;
}
.kpi-value { display: flex; align-items: baseline; gap: 4px; margin-top: 2px; }
.kpi-value strong { font-size: 1.85rem; line-height: 1.05; font-weight: 700; letter-spacing: -.03em; font-variant-numeric: tabular-nums; }
.kpi-value small { color: var(--muted); font-size: 11px; }
.kpi-sub { margin: 0; color: var(--muted); font-size: 11px; line-height: 1.45; min-height: 30px; }
.kpi-visual { margin-top: auto; display: flex; align-items: flex-end; gap: 8px; width: 100%; height: 24px; }
.kpi-bars { display: flex; align-items: flex-end; gap: 2px; height: 100%; width: 58px; flex: none; }
.kpi-bars i { flex: 1; min-width: 3px; border-radius: 1.5px 1.5px 0 0; background: color-mix(in oklch, var(--tone-color) 42%, var(--surface-3)); }
.kpi-track { flex: 1; height: 3px; border-radius: 999px; background: color-mix(in oklch, var(--surface-3) 86%, transparent); overflow: hidden; min-width: 40px; }
.kpi-track span { display: block; height: 100%; border-radius: inherit; background: color-mix(in oklch, var(--tone-color) 68%, transparent); transition: width .8s cubic-bezier(.22,1,.36,1); }

/* ---------- Tabs ---------- */
.wumi-tabs {
  display: flex; gap: 4px; flex-wrap: wrap; padding: 5px; margin-bottom: 14px;
  border: 1px solid var(--border-soft); border-radius: 12px; background: var(--nav);
}
.wumi-tabs button {
  display: inline-flex; align-items: center; gap: 7px; border: 1px solid transparent;
  background: transparent; padding: 7px 12px; color: var(--muted); border-radius: 8px;
}
.wumi-tabs button i { font-style: normal; font-family: ui-monospace, monospace; font-size: 9.5px; opacity: .65; }
.wumi-tabs button:hover { color: var(--ink); background: var(--surface-2); }
.wumi-tabs button.active { color: var(--accent-ink); background: var(--accent-bg); border-color: color-mix(in oklch, var(--accent) 32%, transparent); font-weight: 600; }

.wumi-pane { display: flex; flex-direction: column; gap: 14px; animation: rise .24s ease; }
@keyframes rise { from { opacity: 0; transform: translateY(4px); } to { opacity: 1; transform: none; } }

/* ---------- 通用卡片 ---------- */
.wumi-grid { display: grid; gap: 14px; }
.wumi-grid.two { grid-template-columns: repeat(2, minmax(0, 1fr)); }
.wumi-card {
  background: var(--surface); border: 1px solid var(--border); border-radius: 12px;
  padding: 16px 18px; min-width: 0;
  box-shadow: inset 0 1px 0 color-mix(in oklch, var(--ink) 5%, transparent), var(--shadow);
}
.wc-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; margin-bottom: 12px; }
.wc-head h3 { margin-top: 3px; font-size: 1.02rem; letter-spacing: -.01em; }
.link-btn {
  border: none; background: transparent; color: var(--accent-ink); padding: 2px 4px;
  font-size: 12px; font-weight: 600; white-space: nowrap;
}
.link-btn:hover { background: var(--accent-bg); text-decoration: none; }

/* ---------- 可视化网格 ---------- */
.viz-grid { display: grid; grid-template-columns: repeat(12, minmax(0, 1fr)); gap: 14px; }
.viz-card { display: flex; flex-direction: column; }
.span-8 { grid-column: span 8; }
.span-4 { grid-column: span 4; }
.viz-foot { margin-top: auto; padding-top: 11px; display: flex; justify-content: space-between; gap: 10px; flex-wrap: wrap; color: var(--faint); font-size: 11px; border-top: 1px solid var(--border-soft); }
.viz-foot b { color: var(--ink-2); font-weight: 600; }

.chart-legend { display: flex; gap: 12px; flex-wrap: wrap; color: var(--muted); font-size: 11px; }
.chart-legend span { display: inline-flex; align-items: center; gap: 5px; }
.lg { width: 12px; height: 2px; border-radius: 2px; display: inline-block; }
.lg.traffic { background: var(--accent); }
.lg.facts { background: var(--ok); }
.lg.traces { background: var(--warn); }
.timeline-wrap { position: relative; flex: 1; min-height: 200px; display: flex; flex-direction: column; justify-content: center; }
.timeline-svg { width: 100%; height: auto; display: block; overflow: visible; }
.grid-lines line { stroke: var(--border-soft); stroke-width: 1; stroke-dasharray: 3 5; }
.grid-lines text, .axis-labels text { fill: var(--faint); font-size: 9.5px; font-family: ui-monospace, monospace; }
.area-fill { fill: var(--accent); fill-opacity: .09; }
.line { fill: none; stroke-width: 1.8; stroke-linejoin: round; stroke-linecap: round; }
.line.traffic { stroke: var(--accent); }
.line.facts { stroke: var(--ok); }
.line.traces { stroke: var(--warn); }
.dot.traffic { fill: var(--accent); }
.dot.facts { fill: var(--ok); }
.dot.traces { fill: var(--warn); }
.chart-empty { position: absolute; inset: 0; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 4px; text-align: center; pointer-events: none; }
.chart-empty span { color: var(--ink-2); font-size: 13px; font-weight: 600; }
.chart-empty small { color: var(--faint); font-size: 11.5px; }

.domain-bars, .doctrine-bars { display: flex; flex-direction: column; gap: 10px; flex: 1; justify-content: center; }
.domain-top, .dm-top { display: flex; justify-content: space-between; align-items: baseline; gap: 8px; margin-bottom: 5px; font-size: 12px; color: var(--ink-2); }
.domain-top b { font-family: ui-monospace, monospace; font-size: 12px; }
.dm-top b { font-family: ui-monospace, monospace; font-size: 11.5px; }
.dm-top b small { color: var(--faint); font-weight: 400; font-size: 10px; margin-left: 3px; }
.domain-track, .dm-track { height: 5px; border-radius: 999px; background: color-mix(in oklch, var(--surface-2) 82%, transparent); overflow: hidden; }
.domain-track i, .dm-track i { display: block; height: 100%; border-radius: inherit; transition: width .8s cubic-bezier(.22,1,.36,1); background: color-mix(in oklch, var(--tone-color) 68%, var(--surface-2)); }

.health-body { display: flex; align-items: center; gap: 18px; flex: 1; }
.donut { position: relative; width: 132px; height: 132px; flex: none; }
.donut svg { width: 100%; height: 100%; display: block; }
.donut circle { transition: stroke-dasharray .7s ease, stroke-dashoffset .7s ease; }
.donut-center { position: absolute; inset: 0; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 1px; }
.donut-center strong { font-size: 1.55rem; line-height: 1; font-weight: 700; letter-spacing: -.02em; }
.donut-center strong small { font-size: 11px; color: var(--muted); font-weight: 500; }
.donut-center span { color: var(--faint); font-size: 10px; letter-spacing: .08em; }
.health-list { display: flex; flex-direction: column; gap: 9px; flex: 1; min-width: 0; }
.health-row { display: grid; grid-template-columns: 8px 1fr auto 38px; gap: 7px; align-items: center; font-size: 12px; }
.hr-dot { width: 7px; height: 7px; border-radius: 50%; }
.hr-label { color: var(--muted); }
.health-row b { font-family: ui-monospace, monospace; }
.health-row small { color: var(--faint); text-align: right; font-family: ui-monospace, monospace; }

.pipeline { display: flex; flex-direction: column; gap: 8px; flex: 1; justify-content: center; }
.pipe-step { display: grid; grid-template-columns: 30px 1fr; gap: 10px; align-items: center; padding: 8px 10px; border-radius: 8px; background: var(--nav); border: 1px solid var(--border-soft); }
.pipe-step > span { font-family: ui-monospace, monospace; font-size: 10.5px; color: var(--accent); font-weight: 600; }
.pipe-step > div { display: flex; flex-direction: column; gap: 1px; min-width: 0; }
.pipe-step b { font-size: 12px; }
.pipe-step small { color: var(--muted); font-size: 10.5px; }

.function-matrix { margin-top: 14px; }
.fm-note { color: var(--faint); font-size: 11.5px; }
.fm-grid { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 9px; }
.fm-item {
  display: flex; align-items: center; gap: 10px; text-align: left; padding: 11px 12px;
  border-radius: 10px; border: 1px solid var(--border-soft); background: var(--nav);
  transition: border-color .15s, background-color .15s, transform .15s;
}
.fm-item:hover { border-color: var(--accent); background: var(--surface-2); transform: translateY(-1px); }
.fm-icon { width: 28px; height: 28px; border-radius: 8px; display: grid; place-items: center; background: var(--accent-bg); color: var(--accent-ink); font-size: 13px; flex: none; }
.fm-main { display: flex; flex-direction: column; gap: 1px; min-width: 0; flex: 1; }
.fm-main b { font-size: 12.5px; }
.fm-main small { color: var(--faint); font-size: 10.5px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.fm-arrow { color: var(--faint); font-size: 12px; }
@media (max-width: 1120px) { .fm-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); } }
@media (max-width: 700px) { .fm-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } }

/* ---------- 技能库 ---------- */
.wumi-toolbar { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
.wumi-toolbar input { flex: 1 1 260px; }
.toolbar-meta { color: var(--faint); font-size: 12px; }
.wumi-skills-layout { display: grid; grid-template-columns: minmax(260px, .85fr) minmax(0, 1.4fr); gap: 14px; align-items: start; }
.skill-list { display: flex; flex-direction: column; gap: 6px; max-height: 68vh; overflow: auto; padding-right: 4px; transition: opacity .15s; }
.skill-list.dim { opacity: .55; pointer-events: none; }
.skill-row {
  display: grid; grid-template-columns: 30px 1fr; gap: 8px; text-align: left; padding: 10px 12px;
  border-radius: 9px; border: 1px solid var(--border-soft); background: var(--surface);
}
.skill-row:hover { border-color: var(--faint); background: var(--surface-2); }
.skill-row.active { border-color: var(--accent); background: var(--accent-bg); }
.skill-index { font-family: ui-monospace, monospace; font-size: 10.5px; color: var(--faint); padding-top: 2px; }
.skill-main { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.skill-main b { font-size: 12px; font-family: ui-monospace, monospace; }
.skill-main small { color: var(--muted); font-size: 11px; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.skill-detail { position: sticky; top: 84px; max-height: 74vh; overflow: auto; }
.skill-desc { color: var(--muted); font-size: 12.5px; margin: 0 0 10px; }
.skill-body { margin: 0; padding: 14px; border-radius: 9px; background: var(--nav); border: 1px solid var(--border-soft); font-family: ui-monospace, ui-monospace, monospace; font-size: 11.5px; line-height: 1.65; white-space: pre-wrap; word-break: break-word; color: var(--ink-2); }

/* ---------- 流量观测 ---------- */
.wumi-traffic-form { display: grid; grid-template-columns: 1.2fr 1.4fr .7fr .7fr auto; gap: 10px; align-items: end; padding: 14px 16px; border: 1px solid var(--border-soft); border-radius: 12px; background: var(--surface); }
.wumi-traffic-form label { display: grid; gap: 5px; font-size: 12px; color: var(--muted); }
.wumi-traffic-form .req { color: var(--danger); font-size: 10.5px; margin-left: 4px; }
.form-actions { display: flex; gap: 6px; }
.wumi-traffic-layout { display: grid; grid-template-columns: minmax(280px, .9fr) minmax(0, 1.3fr); gap: 14px; align-items: start; }
.traffic-list { display: flex; flex-direction: column; gap: 6px; max-height: 70vh; overflow: auto; padding-right: 4px; }
.list-caption { font-size: 11px; color: var(--faint); padding: 2px 4px 4px; font-family: ui-monospace, monospace; }
.traffic-row { display: grid; grid-template-columns: 54px 42px 1fr auto; gap: 8px; align-items: center; text-align: left; padding: 9px 10px; background: var(--surface); border: 1px solid var(--border-soft); border-radius: 9px; }
.traffic-row:hover { border-color: var(--faint); background: var(--surface-2); }
.traffic-row.active { border-color: var(--accent); background: var(--accent-bg); }
.tr-method { font-family: ui-monospace, monospace; font-size: 10px; font-weight: 600; padding: 2px 5px; border-radius: 4px; background: var(--surface-2); text-align: center; color: var(--muted); }
.tr-method.POST { color: var(--info); background: var(--info-bg); }
.tr-method.PUT, .tr-method.PATCH { color: var(--warn); background: var(--warn-bg); }
.tr-method.DELETE { color: var(--danger); background: var(--danger-bg); }
.tr-status { font-family: ui-monospace, monospace; font-size: 11px; text-align: center; color: var(--muted); }
.tr-status.ok { color: var(--ok); }
.tr-status.bad { color: var(--danger); }
.tr-main { display: flex; flex-direction: column; min-width: 0; }
.tr-main b { font-size: 12px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.tr-main small { color: var(--muted); font-size: 11px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.tr-meta { display: flex; flex-direction: column; align-items: flex-end; gap: 2px; color: var(--faint); font-size: 10px; white-space: nowrap; }
.traffic-detail { position: sticky; top: 84px; max-height: 76vh; overflow: auto; }
.break { word-break: break-all; font-size: 12.5px; }
.td-meta-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 8px; margin-bottom: 12px; }
.td-meta-grid div { display: flex; flex-direction: column; gap: 2px; padding: 8px; border-radius: 8px; background: var(--nav); border: 1px solid var(--border-soft); }
.td-meta-grid span { color: var(--faint); font-size: 10px; font-family: ui-monospace, monospace; }
.td-meta-grid b { font-size: 11.5px; word-break: break-all; }
.traffic-detail details { margin-bottom: 8px; }
.traffic-detail summary, .doctor-details summary, .ar-checks summary { cursor: pointer; color: var(--accent-ink); font-size: 12px; font-weight: 600; padding: 4px 0; }
.traffic-detail pre, .doctor-details pre, .trace-body pre, .resume-msg pre {
  margin: 6px 0; padding: 10px; max-height: 300px; overflow: auto; border-radius: 8px;
  background: var(--nav); border: 1px solid var(--border-soft);
  font-family: ui-monospace, ui-monospace, monospace; font-size: 11px; line-height: 1.55;
  white-space: pre-wrap; word-break: break-word; color: var(--ink-2);
}
.blob-hint { color: var(--warn); font-size: 11.5px; word-break: break-all; }

/* ---------- 记忆资产 ---------- */
.wumi-subtabs, .wumi-modes { display: flex; gap: 6px; flex-wrap: wrap; align-items: center; }
.wumi-subtabs button, .wumi-modes button { border: 1px solid var(--border-soft); background: var(--surface); color: var(--muted); padding: 6px 12px; font-size: 12px; }
.wumi-subtabs button.active, .wumi-modes button.active { color: var(--accent-ink); background: var(--accent-bg); border-color: color-mix(in oklch, var(--accent) 38%, transparent); font-weight: 600; }
.wumi-subtabs .refresh-btn { margin-left: auto; }

.fact-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
.fact-card { display: flex; flex-direction: column; gap: 7px; }
.fc-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.fc-head time { color: var(--faint); font-size: 11px; }
.conf-badge { font-size: 10px; font-weight: 600; padding: 2px 8px; border-radius: 999px; font-family: ui-monospace, monospace; }
.conf-badge.ok { color: var(--ok); background: var(--ok-bg); }
.conf-badge.info { color: var(--info); background: var(--info-bg); }
.conf-badge.warn { color: var(--warn); background: var(--warn-bg); }
.fc-fact { margin: 0; font-size: 13px; font-weight: 600; line-height: 1.55; }
.fc-ev, .fc-attempts { margin: 0; color: var(--muted); font-size: 12px; line-height: 1.55; word-break: break-word; }
.fc-ev b, .fc-attempts b { color: var(--ink-2); margin-right: 7px; font-weight: 600; }
.fc-foot { color: var(--faint); font-size: 10.5px; font-family: ui-monospace, monospace; margin-top: auto; }

.trace-list, .resume-list, .frontier-list { display: flex; flex-direction: column; gap: 8px; }
.trace-row summary { display: grid; grid-template-columns: 46px 140px 1fr auto; gap: 10px; align-items: center; cursor: pointer; list-style: none; }
.trace-row summary::-webkit-details-marker { display: none; }
.trace-round { font-family: ui-monospace, monospace; font-size: 10.5px; color: var(--accent); }
.trace-row summary b { font-family: ui-monospace, monospace; font-size: 12px; }
.trace-args { color: var(--muted); font-size: 11.5px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.trace-row summary time { color: var(--faint); font-size: 11px; }
.trace-body { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; margin-top: 10px; }

.resume-row { display: flex; justify-content: space-between; align-items: center; gap: 12px; text-align: left; background: var(--surface); }
.resume-row:hover { border-color: var(--faint); background: var(--surface-2); }
.resume-row > div { display: flex; flex-direction: column; gap: 3px; min-width: 0; }
.resume-row b { font-size: 12.5px; font-family: ui-monospace, monospace; }
.resume-row small { color: var(--muted); font-size: 11.5px; }
.resume-msgs { display: flex; flex-direction: column; gap: 8px; max-height: 56vh; overflow: auto; }
.resume-msg { display: grid; grid-template-columns: 52px 1fr; gap: 8px; align-items: start; }
.resume-msg > span { font-size: 10.5px; font-family: ui-monospace, monospace; color: var(--muted); padding: 3px 5px; border-radius: 4px; background: var(--nav); text-align: center; }
.resume-msg.assistant > span { color: var(--info); background: var(--info-bg); }
.resume-msg.tool > span { color: var(--ok); background: var(--ok-bg); }
.resume-msg pre { margin: 0; max-height: 180px; }

.frontier-row { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; }
.frontier-row > div:first-child { display: flex; flex-direction: column; gap: 3px; min-width: 0; }
.frontier-nums { display: flex; align-items: center; gap: 18px; }
.frontier-nums span { display: flex; flex-direction: column; align-items: flex-end; }
.frontier-nums b { font-size: 15px; font-family: ui-monospace, monospace; }
.frontier-nums small, .frontier-nums time { color: var(--faint); font-size: 10.5px; }

/* ---------- 准则体系 ---------- */
.wumi-xss-banner { display: flex; justify-content: space-between; align-items: center; gap: 14px; flex-wrap: wrap; border-left: 2px solid var(--accent); }
.wumi-xss-banner > div { display: flex; flex-direction: column; gap: 6px; min-width: 0; }
.wumi-xss-banner code { font-family: ui-monospace, monospace; font-size: 12px; line-height: 1.6; color: var(--ink); word-break: break-all; white-space: pre-wrap; }
.doctrine-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; }
.doctrine-card h3 { font-size: 1rem; }
.wumi-bullet { margin: 0; padding-left: 18px; display: grid; gap: 7px; color: var(--ink-2); font-size: 12.5px; line-height: 1.65; }
.wumi-bullet code { font-family: ui-monospace, monospace; font-size: 11.5px; padding: 1px 5px; border-radius: 4px; background: var(--surface-2); border: 1px solid var(--border-soft); }
.acceptance-box textarea { font-family: ui-monospace, monospace; font-size: 11.5px; line-height: 1.55; }
.field-note { color: var(--muted); font-size: 12px; margin: -4px 0 10px; }
.accept-actions { display: flex; gap: 6px; flex-wrap: wrap; align-items: center; }
.accept-actions select { width: auto; padding: 7px 9px; font-size: 12px; }
.accept-error { margin-top: 8px; color: var(--danger); font-size: 12.5px; }
.accept-result { margin-top: 12px; display: flex; flex-direction: column; gap: 10px; }
.ar-head { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.ar-badge { font-size: 11.5px; font-weight: 600; padding: 3px 9px; border-radius: 999px; }
.ar-badge.ok { color: var(--ok); background: var(--ok-bg); }
.ar-badge.bad { color: var(--warn); background: var(--warn-bg); }
.ar-mode { color: var(--muted); font-size: 12px; }
.ar-head small { color: var(--faint); margin-left: auto; font-family: ui-monospace, monospace; }
.ar-group { padding: 10px 12px; border-radius: 8px; border: 1px solid var(--border-soft); background: var(--nav); }
.ar-group.bad { border-color: color-mix(in oklch, var(--warn) 35%, var(--border)); }
.ar-group.warn { border-color: color-mix(in oklch, var(--warn) 28%, var(--border)); }
.ar-group > b { font-size: 12px; }
.ar-group ul, .ar-group ol { margin: 6px 0 0; padding-left: 20px; display: grid; gap: 4px; color: var(--ink-2); font-size: 12px; line-height: 1.55; }
.ar-checks ul { list-style: none; padding: 0; margin: 8px 0 0; display: grid; gap: 5px; }
.ar-checks li { display: grid; grid-template-columns: 18px 1fr; gap: 6px; font-size: 12px; color: var(--muted); }
.ar-checks li.pass span { color: var(--ok); }
.ar-checks li.blocker span { color: var(--danger); }
.ar-checks li.warning span { color: var(--warn); }

/* ---------- 运行健康 ---------- */
.kv-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
.kv-grid div { padding: 9px 10px; border-radius: 8px; background: var(--nav); border: 1px solid var(--border-soft); display: flex; flex-direction: column; gap: 2px; }
.kv-grid span { color: var(--faint); font-size: 10px; font-family: ui-monospace, monospace; }
.kv-grid b { font-size: 12px; word-break: break-word; }
.doctor-details { margin-top: 10px; }
.dep-chips { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 6px; }
.dep-chip { font-size: 10.5px; font-family: ui-monospace, monospace; padding: 3px 7px; border-radius: 5px; background: var(--nav); border: 1px solid var(--border-soft); color: var(--muted); }
.dep-chip b { color: var(--ink-2); font-weight: 500; }
.channel-list { display: flex; flex-direction: column; gap: 8px; }
.channel-row { display: flex; gap: 10px; align-items: flex-start; padding: 10px 12px; border-radius: 9px; border: 1px solid var(--border-soft); background: var(--nav); }
.channel-row > div { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.channel-row b { font-size: 12.5px; }
.channel-row small { color: var(--muted); font-size: 11.5px; word-break: break-word; }
.channel-dot { width: 8px; height: 8px; border-radius: 50%; margin-top: 5px; flex: none; background: var(--faint); }
.channel-row.ok .channel-dot { background: var(--ok); box-shadow: 0 0 0 3px var(--ok-bg); }
.channel-row.warn .channel-dot { background: var(--warn); box-shadow: 0 0 0 3px var(--warn-bg); }

.doctor-summary { font-size: 12px; color: var(--ok); font-weight: 600; }
.doctor-summary.bad { color: var(--warn); }
.check-list { display: flex; flex-direction: column; gap: 6px; }
.check-row { display: grid; grid-template-columns: 54px 150px 1fr; gap: 10px; align-items: start; padding: 9px 10px; border-radius: 8px; border: 1px solid var(--border-soft); background: var(--nav); }
.check-pill { font-size: 10px; font-weight: 600; text-align: center; padding: 2px 6px; border-radius: 999px; }
.check-row.ok .check-pill { color: var(--ok); background: var(--ok-bg); }
.check-row.warn .check-pill { color: var(--warn); background: var(--warn-bg); }
.check-row.error .check-pill { color: var(--danger); background: var(--danger-bg); }
.check-row b { font-size: 12.5px; }
.check-detail { color: var(--muted); font-size: 12px; line-height: 1.5; word-break: break-word; }

@media (max-width: 1120px) {
  .kpi-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  .wumi-deck { grid-template-columns: 1fr; }
  .deck-score { border-left: none; border-top: 1px solid var(--border-soft); flex-direction: row; flex-wrap: wrap; justify-content: center; gap: 16px; }
  .span-8, .span-4 { grid-column: span 6; }
  .timeline-card { grid-column: span 12; }
  .wumi-traffic-form { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .form-actions { grid-column: 1 / -1; }
}
@media (max-width: 860px) {
  .wumi-grid.two, .doctrine-grid, .fact-grid, .trace-body { grid-template-columns: 1fr; }
  .span-8, .span-4 { grid-column: span 12; }
  .wumi-skills-layout, .wumi-traffic-layout { grid-template-columns: 1fr; }
  .skill-detail, .traffic-detail { position: static; max-height: none; }
  .skill-list, .traffic-list { max-height: 46vh; }
  .deck-channels { grid-template-columns: 1fr; }
  .trace-row summary { grid-template-columns: 40px 1fr; }
  .trace-args, .trace-row summary time { grid-column: 2; }
  .check-row { grid-template-columns: 48px 1fr; }
  .check-detail { grid-column: 2; }
  .td-meta-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .health-body { flex-direction: column; align-items: stretch; }
  .donut { align-self: center; }
}
@media (max-width: 560px) {
  .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .kv-grid { grid-template-columns: 1fr; }
  .wumi-head-actions { width: 100%; }
  .wumi-head-actions button { flex: 1; }
  .traffic-row { grid-template-columns: 50px 36px 1fr; }
  .tr-meta { display: none; }
  .deck-main { padding: 18px 16px; }
  .deck-score { padding: 16px; }
}
</style>
