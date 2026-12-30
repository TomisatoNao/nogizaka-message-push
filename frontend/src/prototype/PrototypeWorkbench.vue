<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import {
  GROUP_META,
  PROTOTYPE_CATALOG,
} from "./catalog";
import {
  ROLE_OPTIONS,
  SCENARIO_OPTIONS,
  VIEWPORT_PRESETS,
  type ProtoMessage,
  type PrototypeAction,
  type PrototypePageEntry,
  type PrototypeRole,
  type PrototypeScenario,
  type PrototypeViewport,
} from "./types";

type ReviewStatus = "pending" | "redesign" | "keep";

interface PageNote {
  status: ReviewStatus;
  memo: string;
}

const NOTES_STORAGE_KEY = "sakamichi_prototype_notes_v1";

function loadNotes(): Record<string, PageNote> {
  try {
    const raw = window.localStorage.getItem(NOTES_STORAGE_KEY);
    if (!raw) return {};
    return JSON.parse(raw) as Record<string, PageNote>;
  } catch {
    return {};
  }
}

function buildIframeUrl(route: string, scenario: PrototypeScenario, role: PrototypeRole): string {
  const [pathWithQuery, hashPart] = route.split("#");
  const sep = pathWithQuery.includes("?") ? "&" : "?";
  const hash = hashPart ? `#${hashPart}` : "";
  return `${pathWithQuery}${sep}__proto=1&__scenario=${encodeURIComponent(scenario)}&__role=${encodeURIComponent(role)}${hash}`;
}

const selectedId = ref<string>("archive-home");
const searchQuery = ref<string>("");
const viewport = ref<PrototypeViewport>("fluid");
const colorScheme = ref<"light" | "dark">("light");
const scenario = ref<PrototypeScenario>("normal");
const role = ref<PrototypeRole>("admin");
const sidebarOpen = ref<boolean>(true);
const drawerOpen = ref<boolean>(true);
const iframeRef = ref<HTMLIFrameElement | null>(null);
const iframeSrc = ref<string>(buildIframeUrl("/archive?section=home", "normal", "admin"));
const frameReady = ref<boolean>(false);
const actionToast = ref<{ ok: boolean; text: string } | null>(null);
const notesMap = ref<Record<string, PageNote>>(loadNotes());
let toastTimer: number | null = null;

const selectedPage = computed<PrototypePageEntry>(
  () => PROTOTYPE_CATALOG.find((p) => p.id === selectedId.value) ?? PROTOTYPE_CATALOG[0],
);

const filteredPages = computed(() => {
  const q = searchQuery.value.trim().toLowerCase();
  if (!q) return PROTOTYPE_CATALOG;
  return PROTOTYPE_CATALOG.filter(
    (p) =>
      p.title.toLowerCase().includes(q) ||
      p.route.toLowerCase().includes(q) ||
      (p.subGroup || "").toLowerCase().includes(q) ||
      p.summary.toLowerCase().includes(q),
  );
});

const groupedPages = computed(() => {
  const order: Array<PrototypePageEntry["group"]> = ["auth", "archive", "recap", "admin"];
  return order
    .map((group) => ({
      group,
      label: GROUP_META[group].label,
      description: GROUP_META[group].description,
      items: filteredPages.value.filter((p) => p.group === group),
    }))
    .filter((g) => g.items.length > 0);
});

const currentNote = computed<PageNote>(() => {
  return notesMap.value[selectedPage.value.id] ?? { status: "pending", memo: "" };
});

const currentViewportStyle = computed(() => {
  const preset = VIEWPORT_PRESETS[viewport.value];
  return {
    width: preset.width,
    height: preset.height,
  };
});

const totalIssuesCount = computed(() =>
  PROTOTYPE_CATALOG.reduce((sum, p) => sum + p.issues.length, 0),
);

const reviewedCount = computed(() =>
  PROTOTYPE_CATALOG.filter((p) => {
    const n = notesMap.value[p.id];
    return n && (n.status !== "pending" || n.memo.trim().length > 0);
  }).length,
);

function showToast(ok: boolean, text: string) {
  actionToast.value = { ok, text };
  if (toastTimer !== null) window.clearTimeout(toastTimer);
  toastTimer = window.setTimeout(() => {
    actionToast.value = null;
  }, 3000);
}

function postToIframe(msg: ProtoMessage) {
  const win = iframeRef.value?.contentWindow;
  if (!win) return;
  win.postMessage(msg, window.location.origin);
}

function selectPage(page: PrototypePageEntry) {
  selectedId.value = page.id;
  frameReady.value = false;
  iframeSrc.value = buildIframeUrl(page.route, scenario.value, role.value);
}

function reloadFrame() {
  frameReady.value = false;
  const url = buildIframeUrl(selectedPage.value.route, scenario.value, role.value);
  iframeSrc.value = `${url.split("#")[0]}&_t=${Date.now()}${url.includes("#") ? `#${url.split("#")[1]}` : ""}`;
}

function setTheme(next: "light" | "dark") {
  colorScheme.value = next;
  postToIframe({ type: "proto:set-theme", theme: next });
}

function triggerAction(action: PrototypeAction) {
  postToIframe({ type: "proto:trigger-action", action });
}

function openInNewTab() {
  const url = buildIframeUrl(selectedPage.value.route, scenario.value, role.value);
  window.open(url, "_blank", "noopener");
}

function updateNoteStatus(status: ReviewStatus) {
  const id = selectedPage.value.id;
  notesMap.value = {
    ...notesMap.value,
    [id]: { ...(notesMap.value[id] ?? { status: "pending", memo: "" }), status },
  };
}

function updateNoteMemo(memo: string) {
  const id = selectedPage.value.id;
  notesMap.value = {
    ...notesMap.value,
    [id]: { ...(notesMap.value[id] ?? { status: "pending", memo: "" }), memo },
  };
}

async function exportNotesMarkdown() {
  const statusLabel: Record<ReviewStatus, string> = {
    pending: "待评审",
    redesign: "需改造",
    keep: "可保留",
  };
  const lines: string[] = [
    "# 坂道归档前端原型评审摘要",
    "",
    `- 总页面数：${PROTOTYPE_CATALOG.length}`,
    `- 已评审/备注：${reviewedCount.value}`,
    `- 预设诊断问题：${totalIssuesCount.value}`,
    "",
  ];
  for (const page of PROTOTYPE_CATALOG) {
    const note = notesMap.value[page.id];
    const st = note ? statusLabel[note.status] : "待评审";
    lines.push(`## [${st}] ${page.title} (\`${page.route}\`)`);
    if (note?.memo?.trim()) {
      lines.push(`- 评审备注：${note.memo.trim()}`);
    }
  if (page.resolved?.length) {
      lines.push("- 已完成升级：");
      for (const r of page.resolved) {
        lines.push(`  - [x] ${r}`);
      }
    }
    if (page.issues.length) {
      lines.push("- 剩余待优化：");
      for (const issue of page.issues) {
        lines.push(`  - [ ] ${issue}`);
      }
    }
    lines.push("");
  }
  const md = lines.join("\n");
  try {
    await navigator.clipboard.writeText(md);
    showToast(true, "已复制 Markdown 评审摘要到剪贴板");
  } catch {
    showToast(false, "复制失败，请检查浏览器剪贴板权限");
  }
}

watch(notesMap, (val) => {
  try {
    window.localStorage.setItem(NOTES_STORAGE_KEY, JSON.stringify(val));
  } catch {
    // ignore storage errors
  }
}, { deep: true });

watch([scenario, role], ([sc, rl]) => {
  if (sc === "dirty" && selectedPage.value.group === "admin" && frameReady.value) {
    postToIframe({ type: "proto:set-state", scenario: sc, role: rl });
    return;
  }
  if (sc === "preview" && frameReady.value) {
    postToIframe({ type: "proto:set-state", scenario: sc, role: rl });
    return;
  }
  frameReady.value = false;
  iframeSrc.value = buildIframeUrl(selectedPage.value.route, sc, rl);
});

function handleIframeMessage(ev: MessageEvent<ProtoMessage>) {
  if (ev.origin !== window.location.origin) return;
  const data = ev.data;
  if (!data || typeof data !== "object" || !("type" in data)) return;

  if (data.type === "proto:ready") {
    frameReady.value = true;
    postToIframe({ type: "proto:set-theme", theme: colorScheme.value });
  } else if (data.type === "proto:action-result") {
    showToast(data.ok, data.message || (data.ok ? "已触发交互" : "触发失败"));
  }
}

onMounted(() => {
  window.addEventListener("message", handleIframeMessage);
});

onBeforeUnmount(() => {
  window.removeEventListener("message", handleIframeMessage);
  if (toastTimer !== null) window.clearTimeout(toastTimer);
});
</script>

<template>
  <div class="pw-root">
    <!-- Left Sidebar: Complete Page Catalog -->
    <aside class="pw-sidebar" :class="{ 'is-collapsed': !sidebarOpen }">
      <div class="pw-side-head">
        <div class="pw-brand-row">
          <span class="pw-dot" />
          <strong>原型工作台</strong>
          <span class="pw-count">{{ PROTOTYPE_CATALOG.length }} 页</span>
        </div>
        <div class="pw-side-meta">
          全站真实组件 + 离线 Mock · 已评审 {{ reviewedCount }}/{{ PROTOTYPE_CATALOG.length }}
        </div>
        <input
          v-model="searchQuery"
          type="search"
          class="pw-search"
          placeholder="筛选页面、路由或模块…"
        />
      </div>

      <nav class="pw-nav" aria-label="全站原型目录">
        <div v-for="group in groupedPages" :key="group.group" class="pw-group">
          <div class="pw-group-title">
            <span>{{ group.label }}</span>
            <span class="pw-group-num">{{ group.items.length }}</span>
          </div>

          <button
            v-for="item in group.items"
            :key="item.id"
            type="button"
            class="pw-nav-item"
            :class="{ 'is-active': item.id === selectedId }"
            @click="selectPage(item)"
          >
            <div class="pw-nav-top">
              <span class="pw-nav-title">
                <span v-if="item.subGroup" class="pw-subgroup">{{ item.subGroup }}</span>
                {{ item.title }}
              </span>
              <span
                class="pw-status-dot"
                :class="`st-${notesMap[item.id]?.status ?? 'pending'}`"
                :title="notesMap[item.id]?.status ?? 'pending'"
              />
            </div>
            <div class="pw-nav-sub">
              <code class="pw-route">{{ item.route }}</code>
              <span class="pw-pills">
                <span v-if="item.actions.length" class="pw-pill">{{ item.actions.length }} 交互</span>
                <span v-if="item.issues.length" class="pw-pill is-warn">{{ item.issues.length }} 待优化</span>
                <span v-else-if="item.resolved?.length" class="pw-pill is-done">✓ 已升级</span>
              </span>
            </div>
          </button>
        </div>
      </nav>
    </aside>

    <!-- Right Main Workspace -->
    <div class="pw-main">
      <!-- Top Control Toolbar -->
      <header class="pw-toolbar">
        <div class="pw-tb-left">
          <button
            type="button"
            class="pw-btn pw-btn-icon"
            :title="sidebarOpen ? '收起目录' : '展开目录'"
            @click="sidebarOpen = !sidebarOpen"
          >
            ☰
          </button>
          <div class="pw-cur-page">
            <strong>{{ selectedPage.title }}</strong>
            <code>{{ selectedPage.route }}</code>
          </div>
        </div>

        <div class="pw-tb-center">
          <div class="pw-seg" role="group" aria-label="视口预设">
            <button
              v-for="(preset, key) in VIEWPORT_PRESETS"
              :key="key"
              type="button"
              class="pw-seg-btn"
              :class="{ active: viewport === key }"
              @click="viewport = key"
            >
              {{ preset.label }}
            </button>
          </div>

          <div class="pw-seg" role="group" aria-label="主题切换">
            <button
              type="button"
              class="pw-seg-btn"
              :class="{ active: colorScheme === 'light' }"
              @click="setTheme('light')"
            >
              浅色
            </button>
            <button
              type="button"
              class="pw-seg-btn"
              :class="{ active: colorScheme === 'dark' }"
              @click="setTheme('dark')"
            >
              深色
            </button>
          </div>

          <select v-model="scenario" class="pw-select" aria-label="数据场景">
            <option v-for="s in SCENARIO_OPTIONS" :key="s.id" :value="s.id">
              场景：{{ s.label }}
            </option>
          </select>

          <select v-model="role" class="pw-select" aria-label="角色视角">
            <option v-for="r in ROLE_OPTIONS" :key="r.id" :value="r.id">
              角色：{{ r.label }}
            </option>
          </select>
        </div>

        <div class="pw-tb-right">
          <button type="button" class="pw-btn" title="重载原型页面" @click="reloadFrame">
            ↻ 刷新
          </button>
          <button type="button" class="pw-btn" title="新标签打开独立原型页面" @click="openInNewTab">
            ↗ 独立窗口
          </button>
          <button
            type="button"
            class="pw-btn"
            :class="{ 'is-active': drawerOpen }"
            @click="drawerOpen = !drawerOpen"
          >
            诊断笔记 ({{ selectedPage.issues.length }})
          </button>
        </div>
      </header>

      <!-- Contextual Modal/Interaction Trigger Strip -->
      <div v-if="selectedPage.actions.length || actionToast" class="pw-action-bar">
        <span class="pw-action-label">快捷触发交互：</span>
        <button
          v-for="act in selectedPage.actions"
          :key="act.id"
          type="button"
          class="pw-action-chip"
          :title="act.note || act.label"
          @click="triggerAction(act)"
        >
          ⚡ {{ act.label }}
        </button>
        <span
          v-if="actionToast"
          class="pw-action-toast"
          :class="actionToast.ok ? 'is-ok' : 'is-err'"
        >
          {{ actionToast.text }}
        </span>
      </div>

      <!-- Canvas + Critique Drawer -->
      <div class="pw-body">
        <section class="pw-stage">
          <div class="pw-stage-badge">
            <span>{{ VIEWPORT_PRESETS[viewport].badge }}</span>
            <span>·</span>
            <span>{{ frameReady ? "Mock 已连接" : "加载中…" }}</span>
            <span>·</span>
            <span>{{ colorScheme === "dark" ? "Dark" : "Light" }}</span>
          </div>

          <div
            class="pw-frame-wrap"
            :class="{ 'is-fluid': viewport === 'fluid' }"
            :style="currentViewportStyle"
          >
            <iframe
              ref="iframeRef"
              :src="iframeSrc"
              class="pw-iframe"
              title="原型实时预览"
            />
          </div>
        </section>

        <aside v-if="drawerOpen" class="pw-drawer">
          <div class="pw-drawer-sec">
            <div class="pw-drawer-hd">页面说明</div>
            <p class="pw-summary">{{ selectedPage.summary }}</p>
            <div class="pw-files">
              <code v-for="f in selectedPage.sourceFiles" :key="f">{{ f }}</code>
            </div>
          </div>

          <div v-if="selectedPage.resolved?.length" class="pw-drawer-sec">
            <div class="pw-drawer-hd">
              已完成升级
              <span class="pw-pill is-done">{{ selectedPage.resolved.length }}</span>
            </div>
            <ul class="pw-resolved-list">
              <li v-for="(item, idx) in selectedPage.resolved" :key="idx">
                {{ item }}
              </li>
            </ul>
          </div>

          <div class="pw-drawer-sec">
            <div class="pw-drawer-hd">
              剩余待优化项
              <span v-if="selectedPage.issues.length" class="pw-pill is-warn">{{ selectedPage.issues.length }}</span>
            </div>
            <ul v-if="selectedPage.issues.length" class="pw-issue-list">
              <li v-for="(issue, idx) in selectedPage.issues" :key="idx">
                {{ issue }}
              </li>
            </ul>
            <p v-else class="pw-muted">当前页面无遗留高优问题，可直接标记「可保留」或记录新想法。</p>
          </div>

          <div class="pw-drawer-sec pw-drawer-grow">
            <div class="pw-drawer-hd">评审状态与备注（本地保存）</div>
            <div class="pw-seg pw-seg-full">
              <button
                type="button"
                class="pw-seg-btn"
                :class="{ active: currentNote.status === 'pending' }"
                @click="updateNoteStatus('pending')"
              >
                待评审
              </button>
              <button
                type="button"
                class="pw-seg-btn is-redesign"
                :class="{ active: currentNote.status === 'redesign' }"
                @click="updateNoteStatus('redesign')"
              >
                需改造
              </button>
              <button
                type="button"
                class="pw-seg-btn is-keep"
                :class="{ active: currentNote.status === 'keep' }"
                @click="updateNoteStatus('keep')"
              >
                可保留
              </button>
            </div>
            <textarea
              :value="currentNote.memo"
              class="pw-textarea"
              placeholder="记录对这个页面布局、交互、文案或视觉细节的判断…"
              @input="updateNoteMemo(($event.target as HTMLTextAreaElement).value)"
            />
            <button type="button" class="pw-export-btn" @click="exportNotesMarkdown">
              复制全部评审摘要（Markdown）
            </button>
          </div>
        </aside>
      </div>
    </div>
  </div>
</template>

<style scoped>
.pw-root {
  display: flex;
  height: 100vh;
  height: 100dvh;
  width: 100vw;
  overflow: hidden;
  background: #101218;
  color: #e6e8ef;
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Noto Sans SC", sans-serif;
  font-size: 12.5px;
}

.pw-sidebar {
  width: 278px;
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  background: #151821;
  border-right: 1px solid rgba(255, 255, 255, 0.08);
  transition: margin-left 0.18s ease;
}
.pw-sidebar.is-collapsed {
  margin-left: -278px;
}

.pw-side-head {
  padding: 14px 12px 10px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.08);
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.pw-brand-row {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13.5px;
}
.pw-dot {
  width: 8px;
  height: 8px;
  border-radius: 999px;
  background: linear-gradient(135deg, #a78bfa, #e879a9, #38bdf8);
}
.pw-count {
  margin-left: auto;
  padding: 1px 7px;
  border-radius: 999px;
  background: rgba(167, 139, 250, 0.16);
  color: #c4b5fd;
  font-size: 11px;
  font-weight: 600;
}
.pw-side-meta {
  font-size: 11px;
  color: #8b93a7;
}
.pw-search {
  width: 100%;
  height: 32px;
  padding: 0 10px;
  border-radius: 8px;
  border: 1px solid rgba(255, 255, 255, 0.1);
  background: #0d0f14;
  color: #e6e8ef;
  font-size: 12px;
  outline: none;
}
.pw-search:focus {
  border-color: #8b5cf6;
}

.pw-nav {
  flex: 1;
  overflow-y: auto;
  padding: 8px 8px 20px;
}
.pw-group + .pw-group {
  margin-top: 12px;
}
.pw-group-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 4px 8px;
  font-size: 10.5px;
  font-weight: 700;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: #7c859a;
}
.pw-group-num {
  font-family: ui-monospace, monospace;
}

.pw-nav-item {
  width: 100%;
  text-align: left;
  padding: 7px 9px;
  border-radius: 9px;
  border: 1px solid transparent;
  background: transparent;
  color: #cfd4e2;
  cursor: pointer;
  margin-bottom: 2px;
  transition: background 0.12s, border-color 0.12s;
}
.pw-nav-item:hover {
  background: rgba(255, 255, 255, 0.05);
}
.pw-nav-item.is-active {
  background: rgba(139, 92, 246, 0.18);
  border-color: rgba(167, 139, 250, 0.45);
  color: #ffffff;
}
.pw-nav-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
}
.pw-nav-title {
  font-weight: 600;
  font-size: 12.5px;
  display: flex;
  align-items: center;
  gap: 5px;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.pw-subgroup {
  padding: 0 5px;
  border-radius: 4px;
  background: rgba(255, 255, 255, 0.08);
  color: #b4bcd0;
  font-size: 10px;
  font-weight: 600;
}
.pw-status-dot {
  width: 7px;
  height: 7px;
  border-radius: 999px;
  flex-shrink: 0;
  background: #475569;
}
.pw-status-dot.st-redesign {
  background: #f59e0b;
}
.pw-status-dot.st-keep {
  background: #10b981;
}
.pw-nav-sub {
  margin-top: 3px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
}
.pw-route {
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 10px;
  color: #7c859a;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.pw-pills {
  display: inline-flex;
  gap: 4px;
  flex-shrink: 0;
}
.pw-pill {
  padding: 0 5px;
  border-radius: 999px;
  font-size: 9.5px;
  line-height: 1.6;
  background: rgba(255, 255, 255, 0.08);
  color: #cbd5e1;
}
.pw-pill.is-warn {
  background: rgba(245, 158, 11, 0.16);
  color: #fcd34d;
}
.pw-pill.is-done {
  background: rgba(16, 185, 129, 0.18);
  color: #6ee7b7;
}

.pw-main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
}

.pw-toolbar {
  min-height: 48px;
  padding: 6px 12px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  background: #151821;
  border-bottom: 1px solid rgba(255, 255, 255, 0.08);
}
.pw-tb-left,
.pw-tb-center,
.pw-tb-right {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.pw-cur-page {
  display: flex;
  flex-direction: column;
  line-height: 1.25;
}
.pw-cur-page code {
  font-family: ui-monospace, monospace;
  font-size: 10px;
  color: #8b93a7;
}

.pw-btn {
  height: 30px;
  padding: 0 10px;
  border-radius: 7px;
  border: 1px solid rgba(255, 255, 255, 0.11);
  background: #1c202c;
  color: #e6e8ef;
  font-size: 12px;
  cursor: pointer;
  white-space: nowrap;
}
.pw-btn:hover {
  border-color: rgba(167, 139, 250, 0.6);
}
.pw-btn.is-active {
  background: rgba(139, 92, 246, 0.22);
  border-color: rgba(167, 139, 250, 0.6);
  color: #fff;
}
.pw-btn-icon {
  width: 30px;
  padding: 0;
}

.pw-seg {
  display: inline-flex;
  border-radius: 7px;
  overflow: hidden;
  border: 1px solid rgba(255, 255, 255, 0.11);
  background: #0d0f14;
}
.pw-seg-full {
  display: flex;
  width: 100%;
}
.pw-seg-full .pw-seg-btn {
  flex: 1;
}
.pw-seg-btn {
  height: 28px;
  padding: 0 9px;
  border: none;
  background: transparent;
  color: #9aa3b8;
  font-size: 11.5px;
  cursor: pointer;
  white-space: nowrap;
}
.pw-seg-btn + .pw-seg-btn {
  border-left: 1px solid rgba(255, 255, 255, 0.08);
}
.pw-seg-btn.active {
  background: #7c49a6;
  color: #fff;
  font-weight: 600;
}
.pw-seg-btn.is-redesign.active {
  background: #b45309;
}
.pw-seg-btn.is-keep.active {
  background: #059669;
}

.pw-select {
  height: 30px;
  padding: 0 8px;
  border-radius: 7px;
  border: 1px solid rgba(255, 255, 255, 0.11);
  background: #1c202c;
  color: #e6e8ef;
  font-size: 11.5px;
  outline: none;
}

.pw-action-bar {
  padding: 6px 12px;
  background: #12151d;
  border-bottom: 1px solid rgba(255, 255, 255, 0.06);
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}
.pw-action-label {
  font-size: 11px;
  color: #8b93a7;
}
.pw-action-chip {
  height: 25px;
  padding: 0 9px;
  border-radius: 999px;
  border: 1px solid rgba(167, 139, 250, 0.35);
  background: rgba(139, 92, 246, 0.12);
  color: #ddd6fe;
  font-size: 11px;
  cursor: pointer;
}
.pw-action-chip:hover {
  background: rgba(139, 92, 246, 0.28);
}
.pw-action-toast {
  margin-left: auto;
  padding: 2px 9px;
  border-radius: 999px;
  font-size: 11px;
}
.pw-action-toast.is-ok {
  background: rgba(16, 185, 129, 0.18);
  color: #6ee7b7;
}
.pw-action-toast.is-err {
  background: rgba(244, 63, 94, 0.2);
  color: #fda4af;
}

.pw-body {
  flex: 1;
  min-height: 0;
  display: flex;
}

.pw-stage {
  flex: 1;
  min-width: 0;
  min-height: 0;
  overflow: auto;
  padding: 18px;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
  background-color: #0d0f14;
  background-image: radial-gradient(rgba(255, 255, 255, 0.08) 1px, transparent 1px);
  background-size: 20px 20px;
}
.pw-stage-badge {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 3px 10px;
  border-radius: 999px;
  background: rgba(21, 24, 33, 0.9);
  border: 1px solid rgba(255, 255, 255, 0.09);
  color: #9aa3b8;
  font-family: ui-monospace, monospace;
  font-size: 11px;
}
.pw-frame-wrap {
  max-width: 100%;
  border-radius: 12px;
  overflow: hidden;
  border: 1px solid rgba(255, 255, 255, 0.12);
  box-shadow: 0 24px 60px rgba(0, 0, 0, 0.5);
  background: #ffffff;
  flex-shrink: 0;
}
.pw-frame-wrap.is-fluid {
  flex: 1;
  min-height: 600px;
}
.pw-iframe {
  width: 100%;
  height: 100%;
  border: 0;
  display: block;
}

.pw-drawer {
  width: 312px;
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  background: #151821;
  border-left: 1px solid rgba(255, 255, 255, 0.08);
  overflow-y: auto;
}
.pw-drawer-sec {
  padding: 12px 14px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.07);
}
.pw-drawer-grow {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 10px;
  border-bottom: none;
}
.pw-drawer-hd {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.05em;
  color: #9aa3b8;
  margin-bottom: 8px;
}
.pw-summary {
  margin: 0 0 8px;
  line-height: 1.55;
  color: #d7dce8;
}
.pw-files {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.pw-files code {
  font-family: ui-monospace, monospace;
  font-size: 10px;
  color: #8b93a7;
  word-break: break-all;
}
.pw-issue-list {
  margin: 0;
  padding-left: 16px;
  display: flex;
  flex-direction: column;
  gap: 6px;
  line-height: 1.5;
  color: #fde68a;
}
.pw-resolved-list {
  margin: 0;
  padding-left: 16px;
  display: flex;
  flex-direction: column;
  gap: 6px;
  line-height: 1.5;
  color: #6ee7b7;
}
.pw-muted {
  margin: 0;
  color: #7c859a;
}
.pw-textarea {
  flex: 1;
  min-height: 120px;
  width: 100%;
  resize: vertical;
  padding: 9px 10px;
  border-radius: 8px;
  border: 1px solid rgba(255, 255, 255, 0.11);
  background: #0d0f14;
  color: #e6e8ef;
  font-family: inherit;
  font-size: 12px;
  line-height: 1.55;
  outline: none;
}
.pw-textarea:focus {
  border-color: #8b5cf6;
}
.pw-export-btn {
  height: 34px;
  width: 100%;
  border: none;
  border-radius: 8px;
  background: #7c49a6;
  color: #fff;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}
.pw-export-btn:hover {
  background: #6d3f94;
}
</style>
