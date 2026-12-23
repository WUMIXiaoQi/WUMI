<script setup>
import { ref, computed, watch } from "vue";
import { marked } from "marked";
import DOMPurify from "dompurify";
import { api, canWrite, isReadonly } from "../api.js";
import { copyText } from "../clipboard.js";
import { buildEdusrcToolReport, buildReportMd, effectiveSeverity } from "../report.js";

const props = defineProps({ findingId: String, mode: String, srcType: String }); // mode: view | review
const emit = defineEmits(["close", "updated", "toast"]);

const f = ref(null);
const editing = ref(false);
const edit = ref({});
const userSeverity = ref("");
const userNotes = ref("");
const deepenOpen = ref(false);
const deepenText = ref("");
const assistantText = ref("");
const assistantBusy = ref(false);
const assistantMessages = ref([]);
const acceptance = ref(null);
const acceptanceBusy = ref(false);
const DEFAULT_ASSISTANT_WELCOME = "我可以回答这份报告的证据、危害、复现、修复问题。你也可以让我再发一个请求或跑一个简短 curl 做补充验证。";
const SEVS = ["严重", "高危", "中危", "低危"];
const CONF = { confirmed: "确认", likely: "较可信", uncertain: "待复核" };
const isEnterprise = computed(() => props.srcType === "enterprise");

watch(() => props.findingId, async (id) => {
  if (!id) { f.value = null; return; }
  f.value = await api.finding(id);
  const rv = f.value.review || {};
  const e = rv.user_edits || {};
  edit.value = {
    title: e.title ?? f.value.title,
    description: e.description ?? f.value.description,
    affected_scope: e.affected_scope ?? f.value.affected_scope,
    steps: (e.steps ?? f.value.steps ?? []).join("\n"),
    poc: e.poc ?? f.value.poc,
  };
  userSeverity.value = rv.user_severity || rv.severity_final || "";
  userNotes.value = rv.user_notes || "";
  editing.value = false;
  deepenOpen.value = false;
  deepenText.value = "";
  assistantText.value = "";
  assistantBusy.value = false;
  acceptance.value = null;
  const saved = f.value.assistant_messages;
  assistantMessages.value = (saved?.length)
    ? saved
    : [{ role: "assistant", content: DEFAULT_ASSISTANT_WELCOME }];
  runAcceptance();
}, { immediate: true });

async function runAcceptance() {
  if (!f.value) return;
  acceptanceBusy.value = true;
  try {
    const mode = props.srcType || "edusrc";
    const payload = { ...f.value, self_check: f.value.self_check || {} };
    acceptance.value = await api.wumiAcceptanceCheck(payload, mode);
  } catch {
    acceptance.value = null;
  } finally {
    acceptanceBusy.value = false;
  }
}

function renderSafeMd(text) {
  return DOMPurify.sanitize(marked.parse(text || ""));
}

const html = computed(() => f.value ? renderSafeMd(buildReportMd(f.value)) : "");
const effSev = computed(() => f.value ? effectiveSeverity(f.value) : "-");
const review = computed(() => f.value?.review || {});
const confidenceText = computed(() => CONF[review.value.confidence] || review.value.confidence || "-");
const stepCount = computed(() => (f.value?.steps || []).length);
const chainCount = computed(() => (f.value?.kill_chain || []).length);
const readonly = computed(() => !canWrite());
const readonlyOnly = computed(() => isReadonly());

function renderAssistantMd(text) {
  return renderSafeMd(text);
}

async function saveEdits() {
  const user_edits = {
    title: edit.value.title, description: edit.value.description,
    affected_scope: edit.value.affected_scope,
    steps: edit.value.steps.split("\n").map((s) => s.trim()).filter(Boolean),
    poc: edit.value.poc,
  };
  await api.userReview(f.value.id, { user_edits, user_severity: userSeverity.value, user_notes: userNotes.value });
  f.value = await api.finding(f.value.id);
  editing.value = false;
  emit("toast", "已保存修改");
  emit("updated");
}

async function decide(status) {
  const res = await api.userReview(f.value.id, {
    user_status: status, user_severity: userSeverity.value, user_notes: userNotes.value,
  });
  emit("toast", status === "passed"
    ? `已通过 → 进入待提交${res.killsweep_triggered ? "，同类系统验证已启动" : ""}${res.killsweep_skipped_reason ? "，已停止同类递归验证" : ""}`
    : "已驳回");
  emit("updated");
  emit("close");
}

async function submitDeepen() {
  const d = deepenText.value.trim();
  if (!d) { emit("toast", "请先填写继续验证说明"); return; }
  try {
    const r = await api.deepen(f.value.id, d);
    emit("toast", r.message || "已退回，目标重新入队");
    emit("updated");
    emit("close");
  } catch (e) {
    emit("toast", String(e.message || e).replace(/^\d+\s*/, ""));
  }
}

async function markSubmitted() {
  await api.userReview(f.value.id, { submitted: true });
  emit("toast", "已标记为已提交");
  emit("updated");
  emit("close");
}

async function restore() {
  await api.userReview(f.value.id, { user_status: "pending" });
  emit("toast", "已恢复到复审队列");
  emit("updated");
  emit("close");
}

async function restoreArchived() {
  // AI 未采纳（ignored/deepen）：verdict 本非 accepted，只改 user_status 无效，
  // 必须走专用接口把 verdict 改回 accepted 才能真正进复审队列。
  try {
    await api.restoreArchived(f.value.id);
    emit("toast", "已恢复到复审队列");
    emit("updated");
    emit("close");
  } catch (e) {
    emit("toast", String(e.message || e).replace(/^\d+\s*/, ""));
  }
}

function copyMd() {
  copyText(buildReportMd(f.value)).then(() => emit("toast", "报告已复制（Markdown）"))
    .catch(() => emit("toast", "复制失败，请使用导出按钮"));
}
function copyEdusrcJson() {
  const text = JSON.stringify(buildEdusrcToolReport(f.value), null, 2);
  copyText(text).then(() => emit("toast", "已复制 EduSRC 工具 JSON"))
    .catch(() => emit("toast", "复制失败，请使用导出按钮"));
}

const TOOL_LABEL = { http_request: "HTTP 请求", run_shell: "执行命令" };

function stepLabel(ev) {
  if (ev.type === "thinking") return ev.text || "分析中…";
  if (ev.type === "tool_call") return `${TOOL_LABEL[ev.tool] || ev.tool}：${ev.summary || ""}`;
  if (ev.type === "tool_result") return `↳ ${ev.summary || "完成"}`;
  return ev.text || "";
}

/** 聊天输入框 Enter 发送：跳过 IME 组合期（拼音输入法确认候选词时不触发发送）。 */
function onChatEnter(e, fn) {
  if (e.isComposing || e.keyCode === 229) return;
  e.preventDefault();
  fn();
}

async function askAssistant(preset = "") {
  const text = (preset || assistantText.value).trim();
  if (!text || assistantBusy.value || !f.value) return;
  assistantText.value = "";
  assistantMessages.value.push({ role: "user", content: text });
  assistantBusy.value = true;

  // 流式助手回复：steps 实时累积过程，content 为最终答复。
  const liveMsg = { role: "assistant", content: "", steps: [], streaming: true };
  assistantMessages.value.push(liveMsg);
  const idx = assistantMessages.value.length - 1;

  const update = (patch) => {
    assistantMessages.value[idx] = { ...assistantMessages.value[idx], ...patch };
  };
  const pushStep = (ev) => {
    const cur = assistantMessages.value[idx];
    const steps = [...(cur.steps || [])];
    // tool_result 紧跟同名 tool_call，合并展示更清爽。
    if (ev.type === "tool_result" && steps.length && steps[steps.length - 1].type === "tool_call") {
      steps[steps.length - 1] = { ...steps[steps.length - 1], result: stepLabel(ev) };
    } else {
      steps.push({ type: ev.type, label: stepLabel(ev), tool: ev.tool });
    }
    update({ steps });
  };

  try {
    await api.reportAssistantStream(f.value.id, text, (ev) => {
      switch (ev.type) {
        case "thinking":
        case "tool_call":
        case "tool_result":
          pushStep(ev);
          break;
        case "assistant_partial":
          update({ partial: ev.text });
          break;
        case "final":
          update({ content: ev.text || "", partial: "" });
          break;
        case "done":
          update({ content: ev.answer || assistantMessages.value[idx].content || "已完成。", streaming: false, partial: "" });
          break;
        default:
          break;
      }
    });
    if (assistantMessages.value[idx].streaming) {
      update({ streaming: false });
    }
  } catch (e) {
    update({ content: `报告助手异常：${String(e.message || e)}`, streaming: false });
  } finally {
    assistantBusy.value = false;
  }
}
</script>

<template>
  <div class="drawer" :class="{ open: !!findingId }">
    <div v-if="f" class="drawer-content">
      <div class="md-toolbar">
        <button class="copy" @click="copyMd">复制 Markdown</button>
        <button v-if="!isEnterprise" class="copy" @click="copyEdusrcJson">复制 EduSRC JSON</button>
        <button v-if="mode === 'review' && !readonly" @click="editing = !editing">{{ editing ? "预览" : "编辑内容" }}</button>
        <span class="sev-pill" :class="effSev">{{ effSev }}</span>
        <span class="grow"></span>
        <button class="close" @click="emit('close')">×</button>
      </div>

      <!-- 编辑模式 -->
      <div v-if="editing" class="edit-form">
        <label>标题 <input v-model="edit.title" /></label>
        <label>等级
          <select v-model="userSeverity">
            <option v-for="s in SEVS" :key="s" :value="s">{{ s }}</option>
          </select>
        </label>
        <label>描述 <textarea v-model="edit.description" rows="3" /></label>
        <label>影响范围 <textarea v-model="edit.affected_scope" rows="2" /></label>
        <label>复现步骤（每行一步） <textarea v-model="edit.steps" rows="4" /></label>
        <label>PoC <textarea v-model="edit.poc" rows="3" /></label>
        <label>复审备注 <textarea v-model="userNotes" rows="2" placeholder="人工复审意见…" /></label>
        <button class="primary" @click="saveEdits">保存修改</button>
      </div>

      <!-- 预览模式：报告档案 + Markdown + 小助手 -->
      <div v-else class="report-scroll">
        <section class="report-brief">
          <div class="report-brief-main">
            <div class="eyebrow">VULNERABILITY DOSSIER</div>
            <h1>{{ f.review?.user_edits?.title || f.title }}</h1>
            <div class="report-target">{{ f.target_url }}</div>
          </div>
          <div class="report-brief-side">
            <span class="sev-pill" :class="effSev">{{ effSev }}</span>
            <b>{{ review.score ?? "-" }}</b>
            <small>review score</small>
          </div>
        </section>

        <section class="report-facts">
          <div><span>漏洞类型</span><b>{{ f.vuln_type }}</b></div>
          <div><span>归属单位</span><b>{{ f.edu_school || f.owner || "待确认" }}</b></div>
          <div><span>信度</span><b>{{ confidenceText }}</b></div>
          <div><span>复现步骤</span><b>{{ stepCount }}</b></div>
          <div><span>攻击链路</span><b>{{ chainCount }}</b></div>
        </section>

        <article class="markdown-body" v-html="html"></article>

        <section class="wumi-accept-card" :class="{ pass: acceptance?.ok, block: acceptance && !acceptance.ok }">
          <div class="wa-head">
            <div>
              <span class="wa-kicker">WUMI 5.2 特别版 · 交付前自检 · {{ (props.srcType || "edusrc") === "enterprise" ? "企业模式" : "教育模式" }}</span>
              <b>交付前自检</b>
            </div>
            <div class="wa-actions">
              <span v-if="acceptance" class="wa-badge" :class="acceptance.ok ? 'ok' : 'bad'">
                {{ acceptance.ok ? "校验通过" : `${acceptance.blockers?.length || 0} 项待修正` }}
              </span>
              <button @click="runAcceptance" :disabled="acceptanceBusy">{{ acceptanceBusy ? "校验中…" : "重新校验" }}</button>
            </div>
          </div>
          <template v-if="acceptance">
            <p v-if="acceptance.ok && !acceptance.warnings?.length" class="wa-line ok">
              双模式规则校验通过：证据闭环、规则一致性与完整性均无明显缺口。
            </p>
            <div v-if="acceptance.blockers?.length" class="wa-group bad">
              <b>需要补充的事项</b>
              <ul><li v-for="(b, i) in acceptance.blockers" :key="i">{{ b }}</li></ul>
            </div>
            <div v-if="acceptance.warnings?.length" class="wa-group warn">
              <b>观察项</b>
              <ul><li v-for="(w, i) in acceptance.warnings" :key="i">{{ w }}</li></ul>
            </div>
            <div v-if="acceptance.next_steps?.length" class="wa-group">
              <b>推荐动作</b>
              <ol><li v-for="(s, i) in acceptance.next_steps" :key="i">{{ s }}</li></ol>
            </div>
          </template>
        </section>

        <section class="report-assistant">
          <div class="ra-head">
            <div>
              <span>报告助手</span>
              <small>{{ readonlyOnly ? "当前访问级别不支持发送" : readonly ? "只读视角 · 可查看证据与结论" : "围绕证据、影响与复现，输出克制的专业判断" }}</small>
            </div>
            <div v-if="!readonly" class="ra-actions">
              <button @click="askAssistant('按双模式规则评估这份报告的证据闭环，并列出需要补充的事项。')" :disabled="assistantBusy">证据评审</button>
              <button @click="askAssistant('将这份报告提炼为三句可直接面向评审的要点总结。')" :disabled="assistantBusy">要点提炼</button>
            </div>
          </div>
          <div class="ra-log">
            <div v-for="(m, i) in assistantMessages" :key="i" class="ra-msg" :class="m.role">
              <span>{{ m.role === "user" ? "你" : "助手" }}</span>
              <div class="ra-body">
                <!-- 过程步骤（思考 / 工具调用 / 工具结果），实时展示助手在干什么 -->
                <ul v-if="m.steps && m.steps.length" class="ra-steps">
                  <li v-for="(s, si) in m.steps" :key="si" class="ra-step" :class="s.type">
                    <span class="ra-step-ico">{{ s.type === "tool_call" ? "⚙" : s.type === "thinking" ? "…" : "•" }}</span>
                    <span class="ra-step-txt">
                      {{ s.label }}
                      <em v-if="s.result" class="ra-step-res">{{ s.result }}</em>
                    </span>
                  </li>
                </ul>
                <!-- 流式中的思考文字 -->
                <div v-if="m.streaming && m.partial && !m.content" class="ra-md ra-partial" v-html="renderAssistantMd(m.partial)"></div>
                <!-- 最终答复 -->
                <div v-if="m.content" class="ra-md" v-html="renderAssistantMd(m.content)"></div>
                <!-- 流式占位 -->
                <div v-if="m.streaming && !m.content && !m.partial && !(m.steps && m.steps.length)" class="ra-md ra-pending"><p>正在分析…</p></div>
                <span v-if="m.streaming" class="ra-cursor">▍</span>
              </div>
            </div>
          </div>
          <div v-if="!readonly" class="ra-input">
            <textarea v-model="assistantText" rows="2"
              placeholder="例：这个洞为什么不是普通信息泄露？再 curl 一下 PoC 看状态码。"
              @keydown.enter.exact="onChatEnter($event, askAssistant)"></textarea>
            <button class="primary" @click="askAssistant()" :disabled="assistantBusy || !assistantText.trim()">发送</button>
          </div>
        </section>
      </div>

      <!-- 复审操作栏 -->
      <div v-if="mode === 'review' && !readonly" class="review-wrap">
        <!-- 继续深挖附言框（点按钮展开） -->
        <div v-if="deepenOpen" class="deepen-box">
          <label>继续验证说明（写清这一轮要验证的具体接口 / 参数 / 目标）</label>
          <textarea v-model="deepenText" rows="2"
            placeholder="例：用 config.js 里的 SECRET 对 /ashx 接口做 sha1 签名，越权调用取出他人数据并贴出响应"></textarea>
          <div class="deepen-actions">
            <button class="ghost" @click="deepenOpen = false">取消</button>
            <button class="go" @click="submitDeepen">↻ 退回并重新入队</button>
          </div>
        </div>
        <div class="review-bar">
          <div class="rb-sev">
            复审等级：
            <select v-model="userSeverity">
              <option v-for="s in SEVS" :key="s" :value="s">{{ s }}</option>
            </select>
          </div>
          <div class="rb-btns">
            <button class="deep" @click="deepenOpen = !deepenOpen">+ 继续验证</button>
            <button class="ok" @click="decide('passed')">✓ 通过（进待提交）</button>
            <button class="no" @click="decide('rejected')">✕ 不通过</button>
          </div>
        </div>
      </div>

      <!-- 待提交操作栏 -->
      <div v-if="mode === 'submit' && !f.review?.submitted && !readonly" class="review-bar">
        <button class="ok" @click="markSubmitted">标记为已提交</button>
      </div>

      <!-- 已驳回操作栏 -->
      <div v-if="mode === 'rejected' && !readonly" class="review-wrap">
        <div v-if="deepenOpen" class="deepen-box">
          <label>继续验证说明（写清这一轮要验证的具体接口 / 参数 / 目标）</label>
          <textarea v-model="deepenText" rows="2"
            placeholder="例：用泄露的初始密码 123456 实际登录某个真实账号，证明能进系统拿到数据"></textarea>
          <div class="deepen-actions">
            <button class="ghost" @click="deepenOpen = false">取消</button>
            <button class="go" @click="submitDeepen">↻ 退回并重新入队</button>
          </div>
        </div>
        <div class="review-bar">
          <span class="rb-hint">此漏洞已被驳回</span>
          <span class="grow"></span>
          <button class="deep" @click="deepenOpen = !deepenOpen">+ 继续验证</button>
          <button class="ok" @click="restore">↩ 恢复到复审队列</button>
        </div>
      </div>

      <!-- AI 未采纳操作栏（ignored/deepen 归档）：恢复走专用接口改 verdict，才能真正进复审 -->
      <div v-if="mode === 'archived' && !readonly" class="review-wrap">
        <div v-if="deepenOpen" class="deepen-box">
          <label>继续验证说明（写清这一轮要验证的具体接口 / 参数 / 目标）</label>
          <textarea v-model="deepenText" rows="2"
            placeholder="例：用泄露的初始密码 123456 实际登录某个真实账号，证明能进系统拿到数据"></textarea>
          <div class="deepen-actions">
            <button class="ghost" @click="deepenOpen = false">取消</button>
            <button class="go" @click="submitDeepen">↻ 退回并重新入队</button>
          </div>
        </div>
        <div class="review-bar">
          <span class="rb-hint">未通过，可恢复审核或继续验证</span>
          <span class="grow"></span>
          <button class="deep" @click="deepenOpen = !deepenOpen">+ 继续验证</button>
          <button class="ok" @click="restoreArchived">↩ 恢复到复审队列</button>
        </div>
      </div>
    </div>
  </div>
  <div v-if="findingId" class="drawer-mask" @click="emit('close')"></div>
</template>

<style scoped>
.wumi-accept-card {
  margin: 14px 0 18px; padding: 13px 15px; border-radius: 10px;
  border: 1px solid var(--border); background: var(--surface);
}
.wumi-accept-card.pass { border-color: color-mix(in oklch, var(--ok) 40%, var(--border)); }
.wumi-accept-card.block { border-color: color-mix(in oklch, var(--danger) 42%, var(--border)); }
.wa-head { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; }
.wa-head > div:first-child { display: flex; flex-direction: column; gap: 2px; }
.wa-kicker { font-family: "IBM Plex Mono", ui-monospace, monospace; font-size: 10px; letter-spacing: .1em; color: var(--faint); }
.wa-head b { font-size: 13px; }
.wa-actions { display: flex; align-items: center; gap: 7px; }
.wa-actions button { padding: 6px 10px; font-size: 12px; }
.wa-badge { font-size: 11px; font-weight: 600; padding: 2px 8px; border-radius: 999px; }
.wa-badge.ok { color: var(--ok); background: var(--ok-bg); }
.wa-badge.bad { color: var(--danger); background: var(--danger-bg); }
.wa-line { margin: 10px 0 0; font-size: 12.5px; color: var(--muted); }
.wa-line.ok { color: var(--ok); }
.wa-group { margin-top: 10px; padding: 9px 11px; border-radius: 7px; border: 1px solid var(--border-soft); background: var(--nav); }
.wa-group.bad { border-color: color-mix(in oklch, var(--danger) 35%, var(--border)); }
.wa-group.warn { border-color: color-mix(in oklch, var(--warn) 35%, var(--border)); }
.wa-group > b { font-size: 12px; }
.wa-group ul, .wa-group ol { margin: 5px 0 0; padding-left: 19px; display: grid; gap: 4px; color: var(--ink-2); font-size: 12px; line-height: 1.55; }
</style>
