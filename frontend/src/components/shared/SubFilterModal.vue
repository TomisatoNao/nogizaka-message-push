<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";
import { X, Search, AlertCircle, CheckCircle2 } from "lucide-vue-next";
import { useAdminStore, type SubscriptionKey } from "@/core/stores/admin";
import {
  BLOG_CARD_MODE_OPTIONS,
  BLOG_GROUP_OPTIONS,
  SOCIAL_CARD_MODE_OPTIONS,
  TRANSLATION_MODE_OPTIONS,
  buildChannelSubscriptionPreview,
  extractMonitoredSocialAccounts,
  extractMonitorMembers,
  matchMemberFilter,
  normalizeBlogCardMode,
  normalizeSocialCardMode,
  normalizeSocialHandle,
  normalizeTranslationMode,
  type MonitorMemberInfo,
  type SocialPlatformId,
} from "@/core/utils/channelRouting";

const store = useAdminStore();

const draft = reactive<Record<SubscriptionKey, boolean>>({
  push_message: true,
  push_blog: false,
  push_x: false,
  push_instagram: false,
  push_tiktok: false,
  push_tiktok_live: false,
  push_showroom: false,
  push_alert: false,
});

const memberMode = ref<"all" | "selected">("all");
const selectedMembers = ref<string[]>([]);
const memberSearch = ref("");

const blogMode = ref<"all" | "selected">("all");
const selectedBlogGroups = ref<string[]>([]);
const blogCardMode = ref<string>("");

const socialMode = ref<"all" | "selected">("all");
const selectedSocials = ref<string[]>([]);
const socialSearch = ref("");
const socialCardMode = ref<string>("");
const translationMode = ref<string>("bilingual");

const validationError = ref("");

watch(
  () => store.editingChannel,
  (ch) => {
    if (!ch) return;
    draft.push_message = ch.subFlags.push_message;
    draft.push_blog = ch.subFlags.push_blog;
    draft.push_x = ch.subFlags.push_x;
    draft.push_instagram = ch.subFlags.push_instagram;
    draft.push_tiktok = ch.subFlags.push_tiktok;
    draft.push_tiktok_live = ch.subFlags.push_tiktok_live;
    draft.push_showroom = ch.subFlags.push_showroom;
    draft.push_alert = ch.subFlags.push_alert;

    selectedMembers.value = [...ch.members];
    memberMode.value = ch.members.length > 0 ? "selected" : "all";
    memberSearch.value = "";

    selectedBlogGroups.value = [...ch.blogGroups];
    blogMode.value = ch.blogGroups.length > 0 ? "selected" : "all";
    blogCardMode.value = normalizeBlogCardMode(ch.raw.blog_card_mode);

    selectedSocials.value = [...ch.socialFilters];
    socialMode.value = ch.socialFilters.length > 0 ? "selected" : "all";
    socialSearch.value = "";
    socialCardMode.value = normalizeSocialCardMode(ch.raw.social_card_mode);
    translationMode.value = normalizeTranslationMode(ch.raw.translation_mode);

    validationError.value = "";
  },
  { immediate: true },
);

const anySocialEnabled = computed(
  () =>
    draft.push_x ||
    draft.push_instagram ||
    draft.push_tiktok ||
    draft.push_tiktok_live ||
    draft.push_showroom,
);

const showMemberFilterSection = computed(
  () => draft.push_message || (anySocialEnabled.value && socialMode.value === "all"),
);

// ── 成员勾选模型 ───────────────────────────────────────────
const allMembers = computed(() => extractMonitorMembers(store.config));

const groupedMembers = computed(() => {
  const q = memberSearch.value.trim().toLowerCase();
  const filtered = allMembers.value.filter((m) => {
    if (!q) return true;
    return (
      m.name.toLowerCase().includes(q) ||
      m.id.toLowerCase().includes(q) ||
      m.groupLabel.toLowerCase().includes(q)
    );
  });
  const map = new Map<string, MonitorMemberInfo[]>();
  for (const m of filtered) {
    const arr = map.get(m.groupLabel) ?? [];
    arr.push(m);
    map.set(m.groupLabel, arr);
  }
  return Array.from(map.entries()).map(([groupLabel, items]) => ({ groupLabel, items }));
});

const extraCustomMembers = computed(() => {
  return selectedMembers.value.filter(
    (tok) => !allMembers.value.some((m) => matchMemberFilter(m.name, [tok], m.id)),
  );
});

function isMemberSelected(m: MonitorMemberInfo): boolean {
  if (selectedMembers.value.length === 0) return false;
  return matchMemberFilter(m.name, selectedMembers.value, m.id);
}

function toggleMember(m: MonitorMemberInfo) {
  validationError.value = "";
  if (isMemberSelected(m)) {
    selectedMembers.value = selectedMembers.value.filter(
      (tok) => !matchMemberFilter(m.name, [tok], m.id),
    );
  } else {
    selectedMembers.value = [...selectedMembers.value, m.name];
  }
}

function removeMemberToken(tok: string) {
  selectedMembers.value = selectedMembers.value.filter((x) => x !== tok);
}

function selectAllMembers() {
  validationError.value = "";
  const next = [...selectedMembers.value];
  for (const m of allMembers.value) {
    if (!matchMemberFilter(m.name, next, m.id)) {
      next.push(m.name);
    }
  }
  selectedMembers.value = next;
}

function clearMembers() {
  selectedMembers.value = [];
}

// ── 官方博客团体勾选 ─────────────────────────────────────────
function toggleBlogGroup(id: string) {
  validationError.value = "";
  if (selectedBlogGroups.value.includes(id)) {
    selectedBlogGroups.value = selectedBlogGroups.value.filter((g) => g !== id);
  } else {
    selectedBlogGroups.value = [...selectedBlogGroups.value, id];
  }
}

// ── 社媒账号勾选模型（仅展示已勾选平台对应的监控账号）──────────
interface SocialPickerOption {
  key: string;
  platformGroup: string;
  handle: string;
  memberName: string | null;
}

function isSocialPlatformEnabled(platform: SocialPlatformId): boolean {
  if (platform === "x") return draft.push_x;
  if (platform === "instagram") return draft.push_instagram;
  if (platform === "tiktok") return draft.push_tiktok;
  if (platform === "tiktok_live") return draft.push_tiktok_live;
  return draft.push_showroom;
}

const enabledSocialOptions = computed(() => {
  const rawList = extractMonitoredSocialAccounts(store.config);
  const dedup = new Map<string, SocialPickerOption>();
  for (const item of rawList) {
    if (!isSocialPlatformEnabled(item.platform)) continue;
    const platGroup =
      item.platform === "x"
        ? "X / Twitter"
        : item.platform === "instagram"
          ? "Instagram"
          : item.platform === "showroom"
            ? "SHOWROOM 直播"
            : item.platform === "tiktok_live"
              ? "TikTok Live"
              : "TikTok";
    const key = `${platGroup}:${item.handle.toLowerCase()}`;
    if (dedup.has(key)) continue;
    dedup.set(key, {
      key,
      platformGroup: platGroup,
      handle: item.handle,
      memberName: item.memberName,
    });
  }
  return Array.from(dedup.values());
});

const groupedSocialOptions = computed(() => {
  const q = socialSearch.value.trim().replace(/^@/, "").toLowerCase();
  const sections = new Map<string, SocialPickerOption[]>();
  for (const opt of enabledSocialOptions.value) {
    if (q) {
      const hay = `${opt.handle} ${opt.memberName ?? ""} ${opt.platformGroup}`.toLowerCase();
      if (!hay.includes(q)) continue;
    }
    const arr = sections.get(opt.platformGroup) ?? [];
    arr.push(opt);
    sections.set(opt.platformGroup, arr);
  }
  return Array.from(sections.entries()).map(([platformGroup, items]) => ({
    platformGroup,
    items,
  }));
});

const enabledSocialHandles = computed(() => {
  const seen = new Set<string>();
  const handles: string[] = [];
  for (const opt of enabledSocialOptions.value) {
    const low = opt.handle.toLowerCase();
    if (!seen.has(low)) {
      seen.add(low);
      handles.push(opt.handle);
    }
  }
  return handles;
});

const extraCustomSocials = computed(() => {
  const known = new Set(
    extractMonitoredSocialAccounts(store.config).map((item) => item.handle.toLowerCase()),
  );
  return selectedSocials.value.filter(
    (tok) => !known.has(normalizeSocialHandle(tok).toLowerCase()),
  );
});

function isSocialSelected(handle: string): boolean {
  const low = normalizeSocialHandle(handle).toLowerCase();
  return selectedSocials.value.some((tok) => normalizeSocialHandle(tok).toLowerCase() === low);
}

function toggleSocial(handle: string) {
  validationError.value = "";
  const low = normalizeSocialHandle(handle).toLowerCase();
  if (isSocialSelected(handle)) {
    selectedSocials.value = selectedSocials.value.filter(
      (tok) => normalizeSocialHandle(tok).toLowerCase() !== low,
    );
  } else {
    selectedSocials.value = [...selectedSocials.value, normalizeSocialHandle(handle)];
  }
}

function removeSocialToken(tok: string) {
  selectedSocials.value = selectedSocials.value.filter((x) => x !== tok);
}

function selectAllSocials() {
  validationError.value = "";
  const next = [...selectedSocials.value];
  const existing = new Set(next.map((t) => normalizeSocialHandle(t).toLowerCase()));
  for (const h of enabledSocialHandles.value) {
    if (!existing.has(h.toLowerCase())) {
      next.push(h);
      existing.add(h.toLowerCase());
    }
  }
  selectedSocials.value = next;
}

function clearSocials() {
  selectedSocials.value = [];
}

// ── 实时生效预览 ─────────────────────────────────────────────
const effectivePreview = computed(() =>
  buildChannelSubscriptionPreview(
    draft,
    memberMode.value === "selected" ? selectedMembers.value : [],
    draft.push_blog && blogMode.value === "selected" ? selectedBlogGroups.value : [],
    anySocialEnabled.value && socialMode.value === "selected" ? selectedSocials.value : [],
    draft.push_blog ? blogCardMode.value : "",
    {
      memberMode: memberMode.value,
      blogMode: blogMode.value,
      socialMode: socialMode.value,
      socialCardMode: anySocialEnabled.value ? socialCardMode.value : "",
      translationMode: translationMode.value,
    },
  ),
);

function save() {
  if (!store.editingChannel) return;
  const finalMembers = memberMode.value === "selected" ? [...selectedMembers.value] : [];
  const finalBlogGroups =
    draft.push_blog && blogMode.value === "selected" ? [...selectedBlogGroups.value] : [];
  const finalSocials =
    anySocialEnabled.value && socialMode.value === "selected" ? [...selectedSocials.value] : [];

  if (draft.push_message && memberMode.value === "selected" && finalMembers.length === 0) {
    validationError.value =
      "成员范围已选「仅指定成员」，请至少勾选 1 位成员，或切换为「全部监控成员」。";
    return;
  }
  if (draft.push_blog && blogMode.value === "selected" && finalBlogGroups.length === 0) {
    validationError.value =
      "博客范围已选「仅指定团体」，请至少勾选 1 个团体，或切换为「全部三坂博客」。";
    return;
  }
  if (anySocialEnabled.value && socialMode.value === "selected" && finalSocials.length === 0) {
    validationError.value =
      "社媒范围已选「仅指定社媒账号」，请至少勾选 1 个账号，或切换为「跟随成员 / 全部账号」。";
    return;
  }

  store.applySubFlags(
    store.editingChannel.id,
    { ...draft },
    finalMembers,
    finalBlogGroups,
    draft.push_blog ? blogCardMode.value : undefined,
    finalSocials,
    anySocialEnabled.value ? socialCardMode.value : undefined,
    translationMode.value,
  );
}
</script>

<template>
  <Teleport to="body">
    <div
      v-if="store.editingChannel"
      class="fixed inset-0 z-[60] bg-black/55 backdrop-blur-[2px] flex items-center justify-center p-3 sm:p-4"
      role="dialog"
      aria-modal="true"
      aria-label="订阅路由配置"
      @click.self="store.closeSubFilter()"
    >
      <div
        data-testid="sub-filter-modal"
        class="sk-admin-modal w-full max-w-2xl max-h-[92vh] flex flex-col border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-text)] shadow-2xl text-xs"
        style="border-radius: var(--skin-radius);"
      >
        <!-- Header -->
        <div class="flex items-start justify-between gap-3 px-5 py-4 border-b border-[var(--skin-border)] shrink-0">
          <div>
            <div class="text-[11px] font-mono text-[var(--skin-muted)]">{{ store.editingChannel.protocol }}</div>
            <h3 class="text-base font-semibold mt-0.5">{{ store.editingChannel.name }} · 订阅与过滤规则</h3>
          </div>
          <button
            type="button"
            class="p-1 text-[var(--skin-muted)] hover:text-[var(--skin-text)]"
            aria-label="关闭订阅弹窗"
            @click="store.closeSubFilter()"
          >
            <X class="w-4 h-4" />
          </button>
        </div>

        <!-- Body -->
        <div class="p-5 space-y-4 overflow-y-auto flex-1">
          <!-- Section 1: 成员消息 -->
          <div
            class="p-3.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]/60 space-y-3"
            style="border-radius: var(--skin-radius-sm);"
          >
            <label class="flex items-center justify-between cursor-pointer">
              <div>
                <div class="font-semibold text-sm">成员消息（Message）</div>
                <div class="text-[11px] text-[var(--skin-muted)]">推送乃木坂 / 櫻坂 / 日向坂 / Yodel 成员付费消息</div>
              </div>
              <input v-model="draft.push_message" type="checkbox" data-subkey="push_message" class="accent-[var(--skin-accent)] w-4 h-4" />
            </label>

            <div v-if="showMemberFilterSection" class="pt-2.5 border-t border-[var(--skin-border)] space-y-2.5">
              <div class="flex flex-wrap items-center justify-between gap-2">
                <span class="font-medium text-[var(--skin-muted)]">
                  {{ draft.push_message ? "成员接收范围" : "成员范围（用于限定下方跟随成员的社媒账号）" }}
                </span>
                <div class="inline-flex border border-[var(--skin-border)] bg-[var(--skin-surface)] p-0.5 gap-0.5" style="border-radius: var(--skin-radius-sm);">
                  <button
                    type="button"
                    data-testid="member-mode-all"
                    class="px-2.5 py-1 text-[11px] transition"
                    style="border-radius: calc(var(--skin-radius-sm) - 2px);"
                    :class="memberMode === 'all' ? 'bg-[var(--skin-accent)] text-white font-medium' : 'text-[var(--skin-muted)]'"
                    @click="memberMode = 'all'; validationError = ''"
                  >
                    全部监控成员
                  </button>
                  <button
                    type="button"
                    data-testid="member-mode-selected"
                    class="px-2.5 py-1 text-[11px] transition"
                    style="border-radius: calc(var(--skin-radius-sm) - 2px);"
                    :class="memberMode === 'selected' ? 'bg-[var(--skin-accent)] text-white font-medium' : 'text-[var(--skin-muted)]'"
                    @click="memberMode = 'selected'; validationError = ''"
                  >
                    仅指定成员 ({{ selectedMembers.length }})
                  </button>
                </div>
              </div>

              <div v-if="memberMode === 'all'" class="text-[11px] text-[var(--skin-muted)]">
                将自动接收当前及今后新增的所有监控成员消息。
              </div>

              <div v-else class="space-y-2.5" data-testid="member-picker-panel">
                <div class="flex flex-wrap items-center justify-between gap-2">
                  <div v-if="allMembers.length > 12" class="relative flex-1 min-w-[160px]">
                    <Search class="w-3.5 h-3.5 text-[var(--skin-muted)] absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
                    <input
                      v-model="memberSearch"
                      data-testid="member-search-input"
                      type="text"
                      placeholder="筛选下方列表：输入成员名或团体..."
                      class="w-full pl-8 pr-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)]"
                      style="border-radius: var(--skin-radius-sm);"
                    />
                  </div>
                  <div class="flex items-center gap-1.5 ml-auto">
                    <button
                      type="button"
                      class="px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)] hover:border-[var(--skin-accent)]"
                      style="border-radius: var(--skin-radius-sm);"
                      @click="selectAllMembers"
                    >
                      全选 ({{ allMembers.length }})
                    </button>
                    <button
                      type="button"
                      class="px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-muted)]"
                      style="border-radius: var(--skin-radius-sm);"
                      @click="clearMembers"
                    >
                      清空
                    </button>
                  </div>
                </div>

                <div v-if="groupedMembers.length" class="space-y-2 max-h-48 overflow-y-auto pr-1">
                  <div v-for="grp in groupedMembers" :key="grp.groupLabel" class="space-y-1">
                    <div class="text-[10px] font-medium text-[var(--skin-muted)]">{{ grp.groupLabel }}</div>
                    <div class="flex flex-wrap gap-1.5">
                      <label
                        v-for="m in grp.items"
                        :key="`${m.account}-${m.id}-${m.name}`"
                        class="inline-flex items-center gap-1.5 px-2.5 py-1 border cursor-pointer transition select-none"
                        style="border-radius: var(--skin-radius-sm);"
                        :class="
                          isMemberSelected(m)
                            ? 'bg-[var(--skin-accent)]/12 border-[var(--skin-accent)] text-[var(--skin-text)] font-medium'
                            : 'border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-muted)]'
                        "
                      >
                        <input
                          type="checkbox"
                          :checked="isMemberSelected(m)"
                          class="accent-[var(--skin-accent)]"
                          @change="toggleMember(m)"
                        />
                        <span>{{ m.name }}</span>
                      </label>
                    </div>
                  </div>
                </div>
                <div v-else class="text-[11px] text-[var(--skin-muted)] py-2">
                  {{ allMembers.length ? "没有匹配的监控成员" : "当前配置中暂无监控成员，请先在「监控 → 账号与成员」添加" }}
                </div>

                <div v-if="extraCustomMembers.length" class="flex flex-wrap items-center gap-1.5 pt-1">
                  <span class="text-[10px] text-[var(--skin-muted)]">已保存未匹配项（点击可移除）：</span>
                  <button
                    v-for="tok in extraCustomMembers"
                    :key="tok"
                    type="button"
                    class="inline-flex items-center gap-1 px-2 py-0.5 border border-[var(--skin-accent)]/50 bg-[var(--skin-accent)]/10 text-[11px]"
                    style="border-radius: var(--skin-radius-sm);"
                    @click="removeMemberToken(tok)"
                  >
                    <span>{{ tok }}</span>
                    <span>×</span>
                  </button>
                </div>
              </div>
            </div>
          </div>

          <!-- Section 2: 官方博客 -->
          <div
            class="p-3.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]/60 space-y-3"
            style="border-radius: var(--skin-radius-sm);"
          >
            <label class="flex items-center justify-between cursor-pointer">
              <div>
                <div class="font-semibold text-sm">官方博客（Blog）</div>
                <div class="text-[11px] text-[var(--skin-muted)]">按团体推送三坂官方博客更新（不受上方成员白名单限制）</div>
              </div>
              <input v-model="draft.push_blog" type="checkbox" data-subkey="push_blog" class="accent-[var(--skin-accent)] w-4 h-4" />
            </label>

            <div v-if="draft.push_blog" class="pt-2.5 border-t border-[var(--skin-border)] space-y-3">
              <div class="flex flex-wrap items-center justify-between gap-2">
                <span class="font-medium text-[var(--skin-muted)]">博客团体范围</span>
                <div class="inline-flex border border-[var(--skin-border)] bg-[var(--skin-surface)] p-0.5 gap-0.5" style="border-radius: var(--skin-radius-sm);">
                  <button
                    type="button"
                    data-testid="blog-mode-all"
                    class="px-2.5 py-1 text-[11px] transition"
                    style="border-radius: calc(var(--skin-radius-sm) - 2px);"
                    :class="blogMode === 'all' ? 'bg-[var(--skin-accent)] text-white font-medium' : 'text-[var(--skin-muted)]'"
                    @click="blogMode = 'all'; validationError = ''"
                  >
                    全部三坂博客
                  </button>
                  <button
                    type="button"
                    data-testid="blog-mode-selected"
                    class="px-2.5 py-1 text-[11px] transition"
                    style="border-radius: calc(var(--skin-radius-sm) - 2px);"
                    :class="blogMode === 'selected' ? 'bg-[var(--skin-accent)] text-white font-medium' : 'text-[var(--skin-muted)]'"
                    @click="blogMode = 'selected'; validationError = ''"
                  >
                    仅指定团体 ({{ selectedBlogGroups.length }})
                  </button>
                </div>
              </div>

              <div v-if="blogMode === 'selected'" class="flex flex-wrap gap-2">
                <label
                  v-for="g in BLOG_GROUP_OPTIONS"
                  :key="g.id"
                  class="inline-flex items-center gap-1.5 px-3 py-1.5 border cursor-pointer transition select-none"
                  style="border-radius: var(--skin-radius-sm);"
                  :class="
                    selectedBlogGroups.includes(g.id)
                      ? 'bg-[var(--skin-accent)]/12 border-[var(--skin-accent)] text-[var(--skin-text)] font-medium'
                      : 'border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-muted)]'
                  "
                >
                  <input
                    type="checkbox"
                    :checked="selectedBlogGroups.includes(g.id)"
                    class="accent-[var(--skin-accent)]"
                    @change="toggleBlogGroup(g.id)"
                  />
                  <span>{{ g.label }}</span>
                </label>
              </div>

              <div class="space-y-1.5">
                <label for="subBlogCardModeSelect" class="block font-medium text-[var(--skin-muted)]">
                  博客推送展示模式
                </label>
                <select
                  id="subBlogCardModeSelect"
                  v-model="blogCardMode"
                  data-testid="blog-card-mode-select"
                  class="w-full px-3 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)]"
                  style="border-radius: var(--skin-radius-sm);"
                >
                  <option v-for="opt in BLOG_CARD_MODE_OPTIONS" :key="opt.value || 'default'" :value="opt.value">
                    {{ opt.label }}
                  </option>
                </select>
              </div>
            </div>
          </div>

          <!-- Section 3: 社媒与直播 -->
          <div
            class="p-3.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]/60 space-y-3"
            style="border-radius: var(--skin-radius-sm);"
          >
            <div>
              <div class="font-semibold text-sm">社媒与直播监控（Social / Live）</div>
              <div class="text-[11px] text-[var(--skin-muted)]">选择该通道接收的社媒动态与开播/录播完成提醒</div>
            </div>

            <div class="grid grid-cols-2 gap-2">
              <label
                class="flex items-center justify-between px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface)] cursor-pointer"
                style="border-radius: var(--skin-radius-sm);"
              >
                <span>X / Twitter</span>
                <input v-model="draft.push_x" type="checkbox" data-subkey="push_x" class="accent-[var(--skin-accent)] w-4 h-4" />
              </label>
              <label
                class="flex items-center justify-between px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface)] cursor-pointer"
                style="border-radius: var(--skin-radius-sm);"
              >
                <span>Instagram</span>
                <input v-model="draft.push_instagram" type="checkbox" data-subkey="push_instagram" class="accent-[var(--skin-accent)] w-4 h-4" />
              </label>
              <label
                class="flex items-center justify-between px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface)] cursor-pointer"
                style="border-radius: var(--skin-radius-sm);"
              >
                <span>TikTok</span>
                <input v-model="draft.push_tiktok" type="checkbox" data-subkey="push_tiktok" class="accent-[var(--skin-accent)] w-4 h-4" />
              </label>
              <label
                class="flex items-center justify-between px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface)] cursor-pointer"
                style="border-radius: var(--skin-radius-sm);"
              >
                <span>TikTok Live</span>
                <input v-model="draft.push_tiktok_live" type="checkbox" data-subkey="push_tiktok_live" class="accent-[var(--skin-accent)] w-4 h-4" />
              </label>
              <label
                class="flex items-center justify-between px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface)] cursor-pointer col-span-2"
                style="border-radius: var(--skin-radius-sm);"
              >
                <span>SHOWROOM 直播（开播直链 + 录播完成通知）</span>
                <input v-model="draft.push_showroom" type="checkbox" data-subkey="push_showroom" class="accent-[var(--skin-accent)] w-4 h-4" />
              </label>
            </div>

            <div v-if="anySocialEnabled" class="space-y-1.5">
              <label for="subSocialCardModeSelect" class="block font-medium text-[var(--skin-muted)]">
                社媒推送展示模式
              </label>
              <select
                id="subSocialCardModeSelect"
                v-model="socialCardMode"
                data-testid="social-card-mode-select"
                class="w-full px-3 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)]"
                style="border-radius: var(--skin-radius-sm);"
              >
                <option v-for="opt in SOCIAL_CARD_MODE_OPTIONS" :key="opt.value || 'default'" :value="opt.value">
                  {{ opt.label }}
                </option>
              </select>
            </div>

            <div v-if="anySocialEnabled" class="pt-2.5 border-t border-[var(--skin-border)] space-y-2.5">
              <div class="flex flex-wrap items-center justify-between gap-2">
                <span class="font-medium text-[var(--skin-muted)]">社媒账号接收范围</span>
                <div class="inline-flex border border-[var(--skin-border)] bg-[var(--skin-surface)] p-0.5 gap-0.5" style="border-radius: var(--skin-radius-sm);">
                  <button
                    type="button"
                    data-testid="social-mode-all"
                    class="px-2.5 py-1 text-[11px] transition"
                    style="border-radius: calc(var(--skin-radius-sm) - 2px);"
                    :class="socialMode === 'all' ? 'bg-[var(--skin-accent)] text-white font-medium' : 'text-[var(--skin-muted)]'"
                    @click="socialMode = 'all'; validationError = ''"
                  >
                    {{ memberMode === "selected" ? "仅跟随上方成员社媒" : "全部监控社媒账号" }}
                  </button>
                  <button
                    type="button"
                    data-testid="social-mode-selected"
                    class="px-2.5 py-1 text-[11px] transition"
                    style="border-radius: calc(var(--skin-radius-sm) - 2px);"
                    :class="socialMode === 'selected' ? 'bg-[var(--skin-accent)] text-white font-medium' : 'text-[var(--skin-muted)]'"
                    @click="socialMode = 'selected'; validationError = ''"
                  >
                    仅指定社媒账号 ({{ selectedSocials.length }})
                  </button>
                </div>
              </div>

              <div v-if="socialMode === 'all'" class="text-[11px] text-[var(--skin-muted)]">
                <template v-if="memberMode === 'selected' && selectedMembers.length > 0">
                  仅推送上方成员白名单内成员绑定的社媒账号，公共账号不会推送。
                </template>
                <template v-else>
                  将接收已开启平台下的全部监控社媒账号（含公共账号）。
                </template>
              </div>

              <div v-else class="space-y-2.5" data-testid="social-picker-panel">
                <div class="flex flex-wrap items-center justify-between gap-2">
                  <span class="text-[11px] text-[var(--skin-muted)]">
                    勾选下方已开启平台中的监控账号（支持公共账号与成员账号）：
                  </span>
                  <div class="flex items-center gap-1.5 ml-auto">
                    <button
                      type="button"
                      class="px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)] hover:border-[var(--skin-accent)]"
                      style="border-radius: var(--skin-radius-sm);"
                      @click="selectAllSocials"
                    >
                      全选 ({{ enabledSocialHandles.length }})
                    </button>
                    <button
                      type="button"
                      class="px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-muted)]"
                      style="border-radius: var(--skin-radius-sm);"
                      @click="clearSocials"
                    >
                      清空
                    </button>
                  </div>
                </div>

                <div v-if="enabledSocialHandles.length > 12" class="relative">
                  <Search class="w-3.5 h-3.5 text-[var(--skin-muted)] absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
                  <input
                    v-model="socialSearch"
                    data-testid="social-search-input"
                    type="text"
                    placeholder="筛选下方列表：输入 @handle 或成员名..."
                    class="w-full pl-8 pr-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)]"
                    style="border-radius: var(--skin-radius-sm);"
                  />
                </div>

                <div v-if="groupedSocialOptions.length" class="space-y-2 max-h-48 overflow-y-auto pr-1">
                  <div v-for="grp in groupedSocialOptions" :key="grp.platformGroup" class="space-y-1">
                    <div class="text-[10px] font-medium text-[var(--skin-muted)]">{{ grp.platformGroup }}</div>
                    <div class="flex flex-wrap gap-1.5">
                      <label
                        v-for="opt in grp.items"
                        :key="opt.key"
                        class="inline-flex items-center gap-1.5 px-2.5 py-1 border cursor-pointer transition select-none"
                        style="border-radius: var(--skin-radius-sm);"
                        :class="
                          isSocialSelected(opt.handle)
                            ? 'bg-[var(--skin-accent)]/12 border-[var(--skin-accent)] text-[var(--skin-text)] font-medium'
                            : 'border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-muted)]'
                        "
                      >
                        <input
                          type="checkbox"
                          :checked="isSocialSelected(opt.handle)"
                          class="accent-[var(--skin-accent)]"
                          @change="toggleSocial(opt.handle)"
                        />
                        <span class="font-mono">@{{ opt.handle }}</span>
                        <span class="text-[10px] opacity-75">
                          · {{ opt.memberName ?? "公共账号" }}
                        </span>
                      </label>
                    </div>
                  </div>
                </div>
                <div v-else class="text-[11px] text-[var(--skin-muted)] py-2">
                  {{ enabledSocialHandles.length ? "没有匹配的社媒账号" : "已勾选的平台下暂无监控账号，请先在「监控」中绑定成员社媒或添加公共账号" }}
                </div>

                <div v-if="extraCustomSocials.length" class="flex flex-wrap items-center gap-1.5 pt-1">
                  <span class="text-[10px] text-[var(--skin-muted)]">已保存未匹配项（点击可移除）：</span>
                  <button
                    v-for="tok in extraCustomSocials"
                    :key="tok"
                    type="button"
                    class="inline-flex items-center gap-1 px-2 py-0.5 border border-[var(--skin-accent)]/50 bg-[var(--skin-accent)]/10 text-[11px] font-mono"
                    style="border-radius: var(--skin-radius-sm);"
                    @click="removeSocialToken(tok)"
                  >
                    <span>@{{ normalizeSocialHandle(tok) }}</span>
                    <span>×</span>
                  </button>
                </div>
              </div>
            </div>
          </div>

          <!-- Section 4: 单通道翻译展示模式 -->
          <div
            class="p-3.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]/60 space-y-2"
            style="border-radius: var(--skin-radius-sm);"
          >
            <div>
              <div class="font-semibold text-sm">翻译展示模式（Translation Display）</div>
              <div class="text-[11px] text-[var(--skin-muted)]">对成员消息、博客、社媒生效，无需重复调用 AI</div>
            </div>
            <select
              id="subTranslationModeSelect"
              v-model="translationMode"
              data-testid="translation-mode-select"
              class="w-full px-3 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)]"
              style="border-radius: var(--skin-radius-sm);"
            >
              <option v-for="opt in TRANSLATION_MODE_OPTIONS" :key="opt.value" :value="opt.value">
                {{ opt.label }}
              </option>
            </select>
          </div>

          <!-- Section 5: 系统告警 -->
          <div
            class="p-3.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]/60"
            style="border-radius: var(--skin-radius-sm);"
          >
            <label class="flex items-center justify-between cursor-pointer">
              <div>
                <div class="font-semibold text-sm">系统告警（Alert）</div>
                <div class="text-[11px] text-[var(--skin-muted)]">Token 过期、抓取出错或运维异常通知</div>
              </div>
              <input v-model="draft.push_alert" type="checkbox" data-subkey="push_alert" class="accent-[var(--skin-accent)] w-4 h-4" />
            </label>
          </div>
        </div>

        <!-- Live Preview & Validation Footer -->
        <div class="px-5 py-3.5 border-t border-[var(--skin-border)] bg-[var(--skin-surface-2)]/70 space-y-2.5 shrink-0">
          <div
            v-if="validationError"
            data-testid="sub-filter-error"
            class="flex items-start gap-2 px-3 py-2 border border-rose-500/40 bg-rose-500/10 text-rose-600 dark:text-rose-400 text-[11px]"
            style="border-radius: var(--skin-radius-sm);"
          >
            <AlertCircle class="w-3.5 h-3.5 shrink-0 mt-0.5" />
            <span>{{ validationError }}</span>
          </div>

          <div
            data-testid="sub-filter-preview"
            class="flex items-start gap-2 text-[11px] leading-relaxed"
          >
            <CheckCircle2 class="w-3.5 h-3.5 text-emerald-500 shrink-0 mt-0.5" />
            <div class="space-y-0.5 min-w-0">
              <div>
                <span class="font-medium text-[var(--skin-text)]">将推送：</span>
                <span class="text-[var(--skin-text)]">
                  {{ effectivePreview.activeParts.length ? effectivePreview.activeParts.join(" · ") : "暂未勾选任何订阅内容（本通道不接收自动推送）" }}
                </span>
              </div>
              <div v-if="effectivePreview.inactiveLabels.length" class="text-[var(--skin-muted)]">
                不推送：{{ effectivePreview.inactiveLabels.join("、") }}
              </div>
            </div>
          </div>

          <div class="flex items-center justify-end gap-2 pt-1">
            <button
              type="button"
              class="px-3.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-muted)]"
              style="border-radius: var(--skin-radius-sm);"
              @click="store.closeSubFilter()"
            >
              取消
            </button>
            <button
              type="button"
              data-testid="sub-filter-apply"
              class="px-4 py-1.5 text-white font-medium"
              style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
              @click="save"
            >
              应用到草稿
            </button>
          </div>
        </div>
      </div>
    </div>
  </Teleport>
</template>
