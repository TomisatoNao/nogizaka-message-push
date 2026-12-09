<script setup lang="ts">
import { computed, ref } from "vue";
import { Bot, Cpu, Sliders, MessageSquareCode, X } from "lucide-vue-next";
import { useAdminStore } from "@/core/stores/admin";

const store = useAdminStore();
const subtab = ref<"inbound" | "photo" | "aichat">("inbound");

type OneBotFeatureSection = "napcat_inbound" | "napcat_photo" | "napcat_ai_chat";

interface ConfiguredOneBotGroup {
  groupId: string;
  remark: string;
}

const configuredOneBotGroups = computed<ConfiguredOneBotGroup[]>(() => {
  const raw = store.config?.napcat_routes;
  if (!Array.isArray(raw)) return [];
  const out: ConfiguredOneBotGroup[] = [];
  const seen = new Set<string>();
  for (const item of raw) {
    if (!item || typeof item !== "object") continue;
    const obj = item as Record<string, unknown>;
    const gid = String(obj.group_id ?? "").trim();
    if (!gid || seen.has(gid)) continue;
    seen.add(gid);
    out.push({
      groupId: gid,
      remark: String(obj.remark || "").trim(),
    });
  }
  return out;
});

const chatRouteCount = computed<number>(() => {
  const routes = store.config?.ai_routes as Record<string, unknown> | undefined;
  if (Array.isArray(routes?.chat) && routes.chat.length > 0) {
    return routes.chat.filter((r) => (r as Record<string, unknown>)?.enabled !== false).length;
  }
  if (Array.isArray(routes?.message) && routes.message.length > 0) {
    return routes.message.filter((r) => (r as Record<string, unknown>)?.enabled !== false).length;
  }
  return 0;
});

const aichatExplicitMode = ref<"all" | "selected" | null>(null);

function sectionObj(section: OneBotFeatureSection): Record<string, unknown> {
  return (store.config?.[section] as Record<string, unknown>) ?? {};
}

function getAllowedGroupIds(section: OneBotFeatureSection): string[] {
  const raw = sectionObj(section).allowed_groups;
  if (!Array.isArray(raw)) return [];
  const out: string[] = [];
  const seen = new Set<string>();
  for (const x of raw) {
    const gid = String(x ?? "").trim();
    if (gid && !seen.has(gid)) {
      seen.add(gid);
      out.push(gid);
    }
  }
  return out;
}

function getSectionScopeMode(section: OneBotFeatureSection): "all" | "selected" {
  const obj = sectionObj(section);
  const allowed = getAllowedGroupIds(section);
  if (section === "napcat_ai_chat") {
    if (allowed.length > 0) return "selected";
    return aichatExplicitMode.value === "selected" ? "selected" : "all";
  }
  const scope = String(obj.group_scope || "").trim().toLowerCase();
  if (scope === "selected" || scope === "allowlist" || scope === "custom") return "selected";
  if (!scope && allowed.length > 0) return "selected";
  return "all";
}

function setSectionScopeMode(section: OneBotFeatureSection, mode: "all" | "selected") {
  const obj = ensureTopObj(section);
  if (section === "napcat_ai_chat") {
    aichatExplicitMode.value = mode;
    if (mode === "all") {
      obj.allowed_groups = [];
    } else if (getAllowedGroupIds(section).length === 0 && configuredOneBotGroups.value.length > 0) {
      obj.allowed_groups = [configuredOneBotGroups.value[0].groupId];
    }
    return;
  }
  if (mode === "all") {
    obj.group_scope = "routes";
    obj.allowed_groups = [];
  } else {
    obj.group_scope = "selected";
    if (getAllowedGroupIds(section).length === 0 && configuredOneBotGroups.value.length > 0) {
      obj.allowed_groups = [configuredOneBotGroups.value[0].groupId];
    }
  }
}

function toggleSectionGroup(section: OneBotFeatureSection, groupId: string, checked: boolean) {
  const obj = ensureTopObj(section);
  const current = getAllowedGroupIds(section);
  const next = checked
    ? [...current.filter((id) => id !== groupId), groupId]
    : current.filter((id) => id !== groupId);
  obj.allowed_groups = next;
  if (section === "napcat_ai_chat") {
    aichatExplicitMode.value = "selected";
  } else {
    obj.group_scope = "selected";
  }
}

function orphanAllowedGroups(section: OneBotFeatureSection): string[] {
  const known = new Set(configuredOneBotGroups.value.map((g) => g.groupId));
  return getAllowedGroupIds(section).filter((gid) => !known.has(gid));
}

function ensureTopObj(key: string): Record<string, unknown> {
  if (!store.config) return {};
  if (!store.config[key] || typeof store.config[key] !== "object" || Array.isArray(store.config[key])) {
    store.config[key] = {};
  }
  return store.config[key] as Record<string, unknown>;
}

function getTopStr(key: string): string {
  const v = store.config?.[key];
  return v === undefined || v === null ? "" : String(v);
}

function setTopStr(key: string, val: string) {
  if (!store.config) return;
  store.config[key] = val;
}

const inbound = computed(() => (store.config?.napcat_inbound as Record<string, unknown>) ?? {});
const photo = computed(() => (store.config?.napcat_photo as Record<string, unknown>) ?? {});
const aichat = computed(() => (store.config?.napcat_ai_chat as Record<string, unknown>) ?? {});
const qqCmd = computed(() => (store.config?.qq_commands as Record<string, unknown>) ?? {});

function setNested(section: string, key: string, val: unknown) {
  const obj = ensureTopObj(section);
  obj[key] = val;
}

function listToStr(val: unknown): string {
  return Array.isArray(val) ? val.map(String).join(", ") : "";
}

function strToList(s: string): string[] {
  return s.split(/[,，\n]/).map((x) => x.trim()).filter(Boolean);
}

interface AllowOpenidEntry {
  openid: string;
  name: string;
  type: "group" | "user";
}

const newOpenidValue = ref("");
const newOpenidName = ref("");
const newOpenidType = ref<"group" | "user">("group");

const allowOpenidEntries = computed<AllowOpenidEntry[]>(() => {
  const raw = qqCmd.value.allow_openids;
  if (!Array.isArray(raw)) return [];
  const out: AllowOpenidEntry[] = [];
  for (const x of raw) {
    if (typeof x === "string") {
      const openid = x.trim().toUpperCase();
      if (openid) out.push({ openid, name: "", type: "group" });
    } else if (x && typeof x === "object") {
      const obj = x as Record<string, unknown>;
      const openid = String(obj.openid || obj.id || "").trim().toUpperCase();
      if (openid) {
        out.push({
          openid,
          name: String(obj.name || obj.remark || "").trim(),
          type: obj.type === "user" ? "user" : "group",
        });
      }
    }
  }
  return out;
});

function addAllowOpenid() {
  const openid = newOpenidValue.value.trim().toUpperCase();
  if (!openid) return;
  const next: AllowOpenidEntry[] = [
    ...allowOpenidEntries.value.filter((item) => item.openid !== openid),
    {
      openid,
      name: newOpenidName.value.trim(),
      type: newOpenidType.value,
    },
  ];
  setNested("qq_commands", "allow_openids", next);
  newOpenidValue.value = "";
  newOpenidName.value = "";
}

function removeAllowOpenid(idx: number) {
  const next = allowOpenidEntries.value.filter((_, i) => i !== idx);
  setNested("qq_commands", "allow_openids", next);
}
</script>

<template>
  <div class="space-y-5 text-xs">
    <!-- Global OneBot Connection -->
    <div
      class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
      style="border-radius: var(--skin-radius);"
    >
      <h3 class="text-sm font-semibold flex items-center gap-1.5">
        <Bot class="w-4 h-4" />
        OneBot / NapCat 全局连接设置
      </h3>
      <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
        <div>
          <label class="block text-[11px] text-[var(--skin-muted)] mb-1">API Base URL (<code>napcat_api_base</code>)</label>
          <input
            type="text"
            :value="getTopStr('napcat_api_base')"
            placeholder="http://127.0.0.1:3000"
            class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
            style="border-radius: var(--skin-radius-sm);"
            @input="setTopStr('napcat_api_base', ($event.target as HTMLInputElement).value)"
          />
        </div>
        <div>
          <label class="block text-[11px] text-[var(--skin-muted)] mb-1">合并转发默认 QQ (<code>napcat_forward_user_id</code>)</label>
          <input
            type="text"
            :value="getTopStr('napcat_forward_user_id')"
            placeholder="10001"
            class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
            style="border-radius: var(--skin-radius-sm);"
            @input="setTopStr('napcat_forward_user_id', ($event.target as HTMLInputElement).value)"
          />
        </div>
        <div>
          <label class="block text-[11px] text-[var(--skin-muted)] mb-1">合并转发昵称 (<code>napcat_forward_nickname</code>)</label>
          <input
            type="text"
            :value="getTopStr('napcat_forward_nickname')"
            placeholder="Sakamichi Bot"
            class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
            style="border-radius: var(--skin-radius-sm);"
            @input="setTopStr('napcat_forward_nickname', ($event.target as HTMLInputElement).value)"
          />
        </div>
      </div>
    </div>

    <!-- OneBot Advanced 3 Subtabs -->
    <div
      class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-4"
      style="border-radius: var(--skin-radius);"
    >
      <div class="flex flex-wrap items-center justify-between gap-2">
        <h3 class="text-sm font-semibold flex items-center gap-1.5">
          <Sliders class="w-4 h-4" />
          OneBot 高级互动中心（顶层配置）
        </h3>
        <div class="flex flex-wrap gap-1.5">
          <button
            type="button"
            class="px-3 py-1 border"
            style="border-radius: var(--skin-radius-sm);"
            :class="subtab === 'inbound' ? 'bg-[var(--skin-accent)] text-white border-transparent' : 'border-[var(--skin-border)] bg-[var(--skin-surface-2)]'"
            @click="subtab = 'inbound'"
          >
            入站群解析 (napcat_inbound)
          </button>
          <button
            type="button"
            class="px-3 py-1 border"
            style="border-radius: var(--skin-radius-sm);"
            :class="subtab === 'photo' ? 'bg-[var(--skin-accent)] text-white border-transparent' : 'border-[var(--skin-border)] bg-[var(--skin-surface-2)]'"
            @click="subtab = 'photo'"
          >
            随机美图指令 (napcat_photo)
          </button>
          <button
            type="button"
            class="px-3 py-1 border"
            style="border-radius: var(--skin-radius-sm);"
            :class="subtab === 'aichat' ? 'bg-[var(--skin-accent)] text-white border-transparent' : 'border-[var(--skin-border)] bg-[var(--skin-surface-2)]'"
            @click="subtab = 'aichat'"
          >
            AI 拟人群聊 (napcat_ai_chat)
          </button>
        </div>
      </div>

      <!-- Subtab 1: napcat_inbound -->
      <div v-if="subtab === 'inbound'" class="space-y-3">
        <div class="flex flex-wrap gap-4">
          <label class="inline-flex items-center gap-2 cursor-pointer">
            <input type="checkbox" :checked="Boolean(inbound.enabled)" class="accent-[var(--skin-accent)]" @change="setNested('napcat_inbound', 'enabled', ($event.target as HTMLInputElement).checked)" />
            <span>启用入站群解析</span>
          </label>
          <label class="inline-flex items-center gap-2 cursor-pointer">
            <input type="checkbox" :checked="inbound.translate !== false" class="accent-[var(--skin-accent)]" @change="setNested('napcat_inbound', 'translate', ($event.target as HTMLInputElement).checked)" />
            <span>自动翻译解析内容</span>
          </label>
          <label class="inline-flex items-center gap-2 cursor-pointer">
            <input type="checkbox" :checked="Boolean(inbound.archive)" class="accent-[var(--skin-accent)]" @change="setNested('napcat_inbound', 'archive', ($event.target as HTMLInputElement).checked)" />
            <span>归档解析记录</span>
          </label>
        </div>
        <div class="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
          <div>
            <label class="block text-[11px] text-[var(--skin-muted)] mb-1">监听端口 (listen_port)</label>
            <input type="number" :value="Number(inbound.listen_port ?? 8080)" class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono" @input="setNested('napcat_inbound', 'listen_port', Number(($event.target as HTMLInputElement).value))" />
          </div>
          <div>
            <label class="block text-[11px] text-[var(--skin-muted)] mb-1">冷却秒数 (cooldown_seconds)</label>
            <input type="number" :value="Number(inbound.cooldown_seconds ?? 10)" class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono" @input="setNested('napcat_inbound', 'cooldown_seconds', Number(($event.target as HTMLInputElement).value))" />
          </div>
        </div>
        <!-- OneBot Group Picker for napcat_inbound -->
        <div class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] space-y-2" style="border-radius: var(--skin-radius-sm);">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <span class="font-medium text-[11px]">生效 OneBot 群范围</span>
            <div class="flex flex-wrap gap-1.5">
              <button
                type="button"
                data-testid="onebot-scope-inbound-all"
                class="px-2 py-0.5 border text-[11px] transition"
                style="border-radius: var(--skin-radius-sm);"
                :class="getSectionScopeMode('napcat_inbound') === 'all' ? 'bg-[var(--skin-accent)] text-white border-transparent' : 'border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-muted)]'"
                @click="setSectionScopeMode('napcat_inbound', 'all')"
              >
                全部已配置群 ({{ configuredOneBotGroups.length }})
              </button>
              <button
                type="button"
                data-testid="onebot-scope-inbound-selected"
                class="px-2 py-0.5 border text-[11px] transition"
                style="border-radius: var(--skin-radius-sm);"
                :class="getSectionScopeMode('napcat_inbound') === 'selected' ? 'bg-[var(--skin-accent)] text-white border-transparent' : 'border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-muted)]'"
                @click="setSectionScopeMode('napcat_inbound', 'selected')"
              >
                仅勾选指定群
              </button>
            </div>
          </div>
          <div v-if="getSectionScopeMode('napcat_inbound') === 'selected'" class="space-y-1.5">
            <div v-if="configuredOneBotGroups.length" class="flex flex-wrap gap-2">
              <label
                v-for="g in configuredOneBotGroups"
                :key="`inbound-${g.groupId}`"
                class="inline-flex items-center gap-1.5 px-2.5 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)] cursor-pointer"
                style="border-radius: var(--skin-radius-sm);"
              >
                <input
                  type="checkbox"
                  :data-testid="`onebot-group-inbound-${g.groupId}`"
                  :checked="getAllowedGroupIds('napcat_inbound').includes(g.groupId)"
                  class="accent-[var(--skin-accent)]"
                  @change="toggleSectionGroup('napcat_inbound', g.groupId, ($event.target as HTMLInputElement).checked)"
                />
                <span>{{ g.remark || "未命名群" }}</span>
                <span class="font-mono text-[10px] text-[var(--skin-muted)]">({{ g.groupId }})</span>
              </label>
            </div>
            <div v-else class="text-[11px] text-[var(--skin-muted)]">
              暂未在「推送通道管理」配置 OneBot 群路由，请先添加 OneBot 群后再勾选。
            </div>
            <div v-if="orphanAllowedGroups('napcat_inbound').length" class="flex flex-wrap items-center gap-1.5 pt-1 text-[10px] text-[var(--skin-muted)]">
              <span>历史手动群号（未在通道中配置）：</span>
              <button
                v-for="gid in orphanAllowedGroups('napcat_inbound')"
                :key="`inbound-orphan-${gid}`"
                type="button"
                class="inline-flex items-center gap-1 px-1.5 py-0.5 border border-rose-500/30 text-rose-500 font-mono"
                style="border-radius: var(--skin-radius-sm);"
                @click="toggleSectionGroup('napcat_inbound', gid, false)"
              >
                <span>{{ gid }}</span>
                <X class="w-2.5 h-2.5" />
              </button>
            </div>
          </div>
          <div v-else class="text-[11px] text-[var(--skin-muted)]">
            当前对「推送通道管理」中全部 {{ configuredOneBotGroups.length }} 个已配置 OneBot 群开放入站链接解析。
          </div>
        </div>
      </div>

      <!-- Subtab 2: napcat_photo -->
      <div v-else-if="subtab === 'photo'" class="space-y-3">
        <label class="inline-flex items-center gap-2 cursor-pointer">
          <input type="checkbox" :checked="Boolean(photo.enabled)" class="accent-[var(--skin-accent)]" @change="setNested('napcat_photo', 'enabled', ($event.target as HTMLInputElement).checked)" />
          <span>启用群内随机美图指令</span>
        </label>
        <div class="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
          <div>
            <label class="block text-[11px] text-[var(--skin-muted)] mb-1">单用户冷却 (秒)</label>
            <input type="number" :value="Number(photo.cooldown_user_seconds ?? 15)" class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono" @input="setNested('napcat_photo', 'cooldown_user_seconds', Number(($event.target as HTMLInputElement).value))" />
          </div>
          <div>
            <label class="block text-[11px] text-[var(--skin-muted)] mb-1">单群冷却 (秒)</label>
            <input type="number" :value="Number(photo.cooldown_group_seconds ?? 5)" class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono" @input="setNested('napcat_photo', 'cooldown_group_seconds', Number(($event.target as HTMLInputElement).value))" />
          </div>
        </div>
        <!-- OneBot Group Picker for napcat_photo -->
        <div class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] space-y-2" style="border-radius: var(--skin-radius-sm);">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <span class="font-medium text-[11px]">生效 OneBot 群范围</span>
            <div class="flex flex-wrap gap-1.5">
              <button
                type="button"
                data-testid="onebot-scope-photo-all"
                class="px-2 py-0.5 border text-[11px] transition"
                style="border-radius: var(--skin-radius-sm);"
                :class="getSectionScopeMode('napcat_photo') === 'all' ? 'bg-[var(--skin-accent)] text-white border-transparent' : 'border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-muted)]'"
                @click="setSectionScopeMode('napcat_photo', 'all')"
              >
                全部已配置群 ({{ configuredOneBotGroups.length }})
              </button>
              <button
                type="button"
                data-testid="onebot-scope-photo-selected"
                class="px-2 py-0.5 border text-[11px] transition"
                style="border-radius: var(--skin-radius-sm);"
                :class="getSectionScopeMode('napcat_photo') === 'selected' ? 'bg-[var(--skin-accent)] text-white border-transparent' : 'border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-muted)]'"
                @click="setSectionScopeMode('napcat_photo', 'selected')"
              >
                仅勾选指定群
              </button>
            </div>
          </div>
          <div v-if="getSectionScopeMode('napcat_photo') === 'selected'" class="space-y-1.5">
            <div v-if="configuredOneBotGroups.length" class="flex flex-wrap gap-2">
              <label
                v-for="g in configuredOneBotGroups"
                :key="`photo-${g.groupId}`"
                class="inline-flex items-center gap-1.5 px-2.5 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)] cursor-pointer"
                style="border-radius: var(--skin-radius-sm);"
              >
                <input
                  type="checkbox"
                  :data-testid="`onebot-group-photo-${g.groupId}`"
                  :checked="getAllowedGroupIds('napcat_photo').includes(g.groupId)"
                  class="accent-[var(--skin-accent)]"
                  @change="toggleSectionGroup('napcat_photo', g.groupId, ($event.target as HTMLInputElement).checked)"
                />
                <span>{{ g.remark || "未命名群" }}</span>
                <span class="font-mono text-[10px] text-[var(--skin-muted)]">({{ g.groupId }})</span>
              </label>
            </div>
            <div v-else class="text-[11px] text-[var(--skin-muted)]">
              暂未在「推送通道管理」配置 OneBot 群路由，请先添加 OneBot 群后再勾选。
            </div>
            <div v-if="orphanAllowedGroups('napcat_photo').length" class="flex flex-wrap items-center gap-1.5 pt-1 text-[10px] text-[var(--skin-muted)]">
              <span>历史手动群号（未在通道中配置）：</span>
              <button
                v-for="gid in orphanAllowedGroups('napcat_photo')"
                :key="`photo-orphan-${gid}`"
                type="button"
                class="inline-flex items-center gap-1 px-1.5 py-0.5 border border-rose-500/30 text-rose-500 font-mono"
                style="border-radius: var(--skin-radius-sm);"
                @click="toggleSectionGroup('napcat_photo', gid, false)"
              >
                <span>{{ gid }}</span>
                <X class="w-2.5 h-2.5" />
              </button>
            </div>
          </div>
          <div v-else class="text-[11px] text-[var(--skin-muted)]">
            当前对「推送通道管理」中全部 {{ configuredOneBotGroups.length }} 个已配置 OneBot 群开放随机美图指令。
            <span v-if="getAllowedGroupIds('napcat_photo').length" class="text-amber-500">
              （检测到历史白名单 {{ getAllowedGroupIds('napcat_photo').join(", ") }}，因范围设为“全部”未生效；如需限定群请点右侧「仅勾选指定群」）
            </span>
          </div>
        </div>
      </div>

      <!-- Subtab 3: napcat_ai_chat -->
      <div v-else class="space-y-3">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <div class="flex flex-wrap gap-4">
            <label class="inline-flex items-center gap-2 cursor-pointer">
              <input type="checkbox" :checked="Boolean(aichat.enabled)" class="accent-[var(--skin-accent)]" @change="setNested('napcat_ai_chat', 'enabled', ($event.target as HTMLInputElement).checked)" />
              <span>启用 AI 拟人群聊</span>
            </label>
            <label class="inline-flex items-center gap-2 cursor-pointer">
              <input type="checkbox" :checked="aichat.require_at !== false" class="accent-[var(--skin-accent)]" @change="setNested('napcat_ai_chat', 'require_at', ($event.target as HTMLInputElement).checked)" />
              <span>需要 @Bot 触发 (require_at)</span>
            </label>
          </div>
          <div
            class="inline-flex items-center gap-1.5 px-2.5 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[11px] text-[var(--skin-muted)]"
            style="border-radius: var(--skin-radius-sm);"
          >
            <Cpu class="w-3.5 h-3.5 shrink-0" />
            <span>模型由「定时任务与 AI → QQ 群聊」统一接管（已配 {{ chatRouteCount }} 个模型）</span>
          </div>
        </div>

        <!-- OneBot Group Picker for napcat_ai_chat -->
        <div class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] space-y-2" style="border-radius: var(--skin-radius-sm);">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <span class="font-medium text-[11px]">允许交互的 OneBot 群</span>
            <div class="flex flex-wrap gap-1.5">
              <button
                type="button"
                data-testid="onebot-scope-aichat-all"
                class="px-2 py-0.5 border text-[11px] transition"
                style="border-radius: var(--skin-radius-sm);"
                :class="getSectionScopeMode('napcat_ai_chat') === 'all' ? 'bg-[var(--skin-accent)] text-white border-transparent' : 'border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-muted)]'"
                @click="setSectionScopeMode('napcat_ai_chat', 'all')"
              >
                全部已配置群 ({{ configuredOneBotGroups.length }})
              </button>
              <button
                type="button"
                data-testid="onebot-scope-aichat-selected"
                class="px-2 py-0.5 border text-[11px] transition"
                style="border-radius: var(--skin-radius-sm);"
                :class="getSectionScopeMode('napcat_ai_chat') === 'selected' ? 'bg-[var(--skin-accent)] text-white border-transparent' : 'border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-muted)]'"
                @click="setSectionScopeMode('napcat_ai_chat', 'selected')"
              >
                仅勾选指定群
              </button>
            </div>
          </div>
          <div v-if="getSectionScopeMode('napcat_ai_chat') === 'selected'" class="space-y-1.5">
            <div v-if="configuredOneBotGroups.length" class="flex flex-wrap gap-2">
              <label
                v-for="g in configuredOneBotGroups"
                :key="`aichat-${g.groupId}`"
                class="inline-flex items-center gap-1.5 px-2.5 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)] cursor-pointer"
                style="border-radius: var(--skin-radius-sm);"
              >
                <input
                  type="checkbox"
                  :data-testid="`onebot-group-aichat-${g.groupId}`"
                  :checked="getAllowedGroupIds('napcat_ai_chat').includes(g.groupId)"
                  class="accent-[var(--skin-accent)]"
                  @change="toggleSectionGroup('napcat_ai_chat', g.groupId, ($event.target as HTMLInputElement).checked)"
                />
                <span>{{ g.remark || "未命名群" }}</span>
                <span class="font-mono text-[10px] text-[var(--skin-muted)]">({{ g.groupId }})</span>
              </label>
            </div>
            <div v-else class="text-[11px] text-[var(--skin-muted)]">
              暂未在「推送通道管理」配置 OneBot 群路由，请先添加 OneBot 群后再勾选。
            </div>
            <div v-if="orphanAllowedGroups('napcat_ai_chat').length" class="flex flex-wrap items-center gap-1.5 pt-1 text-[10px] text-[var(--skin-muted)]">
              <span>历史手动群号（未在通道中配置）：</span>
              <button
                v-for="gid in orphanAllowedGroups('napcat_ai_chat')"
                :key="`aichat-orphan-${gid}`"
                type="button"
                class="inline-flex items-center gap-1 px-1.5 py-0.5 border border-rose-500/30 text-rose-500 font-mono"
                style="border-radius: var(--skin-radius-sm);"
                @click="toggleSectionGroup('napcat_ai_chat', gid, false)"
              >
                <span>{{ gid }}</span>
                <X class="w-2.5 h-2.5" />
              </button>
            </div>
          </div>
          <div v-else class="text-[11px] text-[var(--skin-muted)]">
            当前对「推送通道管理」中全部 {{ configuredOneBotGroups.length }} 个已配置 OneBot 群开放 AI 拟人群聊。
          </div>
        </div>

        <div>
          <label class="block text-[11px] text-[var(--skin-muted)] mb-1">触发关键词（逗号分隔，未勾「需要 @Bot 触发」时用于唤醒）</label>
          <input type="text" :value="listToStr(aichat.trigger_keywords)" class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]" @input="setNested('napcat_ai_chat', 'trigger_keywords', strToList(($event.target as HTMLInputElement).value))" />
        </div>
        <div>
          <label class="block text-[11px] text-[var(--skin-muted)] mb-1">人设系统提示词 (system_prompt)</label>
          <textarea
            rows="3"
            :value="String(aichat.system_prompt || '')"
            class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
            style="border-radius: var(--skin-radius-sm);"
            @input="setNested('napcat_ai_chat', 'system_prompt', ($event.target as HTMLTextAreaElement).value)"
          ></textarea>
        </div>
      </div>
    </div>

    <!-- QQ Commands Global Settings (qq_commands) -->
    <div
      class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
      style="border-radius: var(--skin-radius);"
    >
      <h3 class="text-sm font-semibold flex items-center gap-1.5">
        <MessageSquareCode class="w-4 h-4" />
        QQ 官方 Bot 全局指令设置（<code>qq_commands</code>）
      </h3>
      <div class="flex flex-wrap gap-4">
        <label class="inline-flex items-center gap-2 cursor-pointer">
          <input type="checkbox" :checked="Boolean(qqCmd.enabled)" class="accent-[var(--skin-accent)]" @change="setNested('qq_commands', 'enabled', ($event.target as HTMLInputElement).checked)" />
          <span>启用 QQ Bot 智能指令</span>
        </label>
        <label class="inline-flex items-center gap-2 cursor-pointer">
          <input type="checkbox" :checked="qqCmd.translate_social !== false" class="accent-[var(--skin-accent)]" @change="setNested('qq_commands', 'translate_social', ($event.target as HTMLInputElement).checked)" />
          <span>指令解析社媒自动翻译</span>
        </label>
      </div>
      <div class="space-y-2.5">
        <div>
          <label class="block text-[11px] text-[var(--skin-muted)] mb-1">指令模式</label>
          <select
            :value="String(qqCmd.mode || 'configured')"
            class="w-full sm:w-64 px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
            style="border-radius: var(--skin-radius-sm);"
            @change="setNested('qq_commands', 'mode', ($event.target as HTMLSelectElement).value)"
          >
            <option value="configured">仅已配置通道 / 授权白名单 (configured)</option>
            <option value="all">允许全部群聊与私聊 (all)</option>
            <option value="group">仅群聊 (group)</option>
            <option value="user">仅私聊 (user)</option>
          </select>
        </div>

        <div class="space-y-2">
          <label class="block text-[11px] text-[var(--skin-muted)]">授权 OpenID 白名单（{{ allowOpenidEntries.length }} 项）</label>
          <div v-if="allowOpenidEntries.length" class="space-y-1.5">
            <div
              v-for="(entry, idx) in allowOpenidEntries"
              :key="`${entry.openid}-${idx}`"
              class="flex flex-wrap items-center justify-between gap-2 px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
              style="border-radius: var(--skin-radius-sm);"
            >
              <div class="min-w-0 flex flex-wrap items-center gap-2">
                <span class="px-1.5 py-0.5 text-[10px] border border-[var(--skin-border)] bg-[var(--skin-surface)]">
                  {{ entry.type === "user" ? "私聊" : "群聊" }}
                </span>
                <span class="font-mono text-[11px] break-all">{{ entry.openid }}</span>
                <span v-if="entry.name" class="text-[11px] text-[var(--skin-muted)]">({{ entry.name }})</span>
              </div>
              <button
                type="button"
                class="px-2 py-0.5 text-[11px] text-rose-500 border border-rose-500/30 hover:bg-rose-500/10 shrink-0"
                style="border-radius: var(--skin-radius-sm);"
                @click="removeAllowOpenid(idx)"
              >
                移除
              </button>
            </div>
          </div>
          <div v-else class="text-[11px] text-[var(--skin-muted)]">暂未配置额外授权 OpenID</div>

          <div class="flex flex-wrap gap-2">
            <input
              v-model="newOpenidValue"
              type="text"
              placeholder="输入 OpenID..."
              class="flex-1 min-w-[180px] px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
              style="border-radius: var(--skin-radius-sm);"
            />
            <input
              v-model="newOpenidName"
              type="text"
              placeholder="备注名称（可选）"
              class="w-36 px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
              style="border-radius: var(--skin-radius-sm);"
            />
            <select
              v-model="newOpenidType"
              class="px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
              style="border-radius: var(--skin-radius-sm);"
            >
              <option value="group">群聊</option>
              <option value="user">私聊</option>
            </select>
            <button
              type="button"
              class="px-3 py-1.5 text-white font-medium shrink-0"
              style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
              @click="addAllowOpenid"
            >
              添加
            </button>
          </div>
        </div>
      </div>
    </div>

    <!-- Telegram Global Settings -->
    <div
      class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
      style="border-radius: var(--skin-radius);"
    >
      <h3 class="text-sm font-semibold flex items-center gap-1.5">
        <Bot class="w-4 h-4" />
        Telegram Bot 全局设置
      </h3>
      <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
        <div>
          <label class="block text-[11px] text-[var(--skin-muted)] mb-1">Telegram API 地址（可选反代）</label>
          <input
            type="text"
            :value="getTopStr('tg_api_base')"
            placeholder="默认 https://api.telegram.org"
            class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
            style="border-radius: var(--skin-radius-sm);"
            @input="setTopStr('tg_api_base', ($event.target as HTMLInputElement).value)"
          />
        </div>
        <div>
          <label class="block text-[11px] text-[var(--skin-muted)] mb-1">默认发送超时（秒）</label>
          <input
            type="number"
            min="5"
            :value="Number(store.config?.tg_send_timeout ?? 30)"
            class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
            style="border-radius: var(--skin-radius-sm);"
            @input="store.config && (store.config.tg_send_timeout = Number(($event.target as HTMLInputElement).value))"
          />
        </div>
        <div>
          <label class="block text-[11px] text-[var(--skin-muted)] mb-1">独立代理覆盖（留空沿用全局代理）</label>
          <input
            type="text"
            :value="getTopStr('tg_proxy')"
            placeholder="http://127.0.0.1:7890"
            class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
            style="border-radius: var(--skin-radius-sm);"
            @input="setTopStr('tg_proxy', ($event.target as HTMLInputElement).value)"
          />
        </div>
      </div>
    </div>
  </div>
</template>
