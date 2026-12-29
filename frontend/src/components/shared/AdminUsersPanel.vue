<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { Users, UserPlus, Trash2, KeyRound, Shield, X } from "lucide-vue-next";
import { apiRequest } from "@/core/api/client";
import { useAdminStore } from "@/core/stores/admin";

interface UserRecord {
  username: string;
  role: string;
  is_me?: boolean;
  capabilities?: string[];
  permission_grants?: Record<string, { enabled?: boolean; daily_limit?: number; expires_at?: number | null }>;
}

const BLOG_TRANSLATE_PERM = "archive.blog.translate";

function getBlogTranslateGrant(u: UserRecord) {
  return u.permission_grants?.[BLOG_TRANSLATE_PERM] ?? u.permission_grants?.blog_translate;
}

function formatBlogTranslateStatus(u: UserRecord): string {
  if (u.role === "admin") return "管理员全权限";
  const grant = getBlogTranslateGrant(u);
  const enabled = Boolean(grant?.enabled || u.capabilities?.includes(BLOG_TRANSLATE_PERM));
  if (!enabled) return "未授权";
  const limit = grant?.daily_limit ?? 10;
  const exp = grant?.expires_at ? ` · 至 ${new Date(grant.expires_at * 1000).toISOString().slice(0, 10)}` : "";
  return `✓ 已授权（每日 ${limit} 次${exp}）`;
}

const store = useAdminStore();
const users = ref<UserRecord[]>([]);
const loadingUsers = ref(false);
const loadError = ref("");
const busy = ref(false);
const feedback = ref("");

const newUsername = ref("");
const newPassword = ref("");
const newRole = ref<"viewer" | "admin">("viewer");

// Styled Vue Modals (replacing window.prompt)
const pwdModalUser = ref<string | null>(null);
const pwdModalInput = ref("");

const permModalUser = ref<UserRecord | null>(null);
const permEnabled = ref(true);
const permDailyLimit = ref(10);
const permExpiresDate = ref("");

const allowAnonymous = computed({
  get: () => {
    const auth = store.config?.auth as Record<string, unknown> | undefined;
    return Boolean(auth?.archive_public);
  },
  set: (v: boolean) => {
    if (!store.config) return;
    if (!store.config.auth || typeof store.config.auth !== "object" || Array.isArray(store.config.auth)) {
      store.config.auth = {};
    }
    (store.config.auth as Record<string, unknown>).archive_public = v;
  },
});

const sessionHours = computed({
  get: () => {
    const auth = store.config?.auth as Record<string, unknown> | undefined;
    const raw = Number(auth?.session_hours ?? 12);
    return Number.isFinite(raw) && raw >= 1 ? raw : 12;
  },
  set: (v: number) => {
    if (!store.config) return;
    if (!store.config.auth || typeof store.config.auth !== "object" || Array.isArray(store.config.auth)) {
      store.config.auth = {};
    }
    if (Number.isFinite(v) && v >= 1) {
      (store.config.auth as Record<string, unknown>).session_hours = Math.trunc(v);
    }
  },
});

async function loadUsers() {
  loadingUsers.value = true;
  loadError.value = "";
  try {
    const res = await apiRequest<{ ok: boolean; users?: UserRecord[] }>("/api/users");
    users.value = res.users ?? [];
  } catch (err) {
    loadError.value = err instanceof Error ? err.message : "加载用户列表失败";
    users.value = [];
  } finally {
    loadingUsers.value = false;
  }
}

async function addUser() {
  if (!newUsername.value.trim() || !newPassword.value.trim()) {
    feedback.value = "请输入用户名和初始密码";
    return;
  }
  busy.value = true;
  feedback.value = "";
  try {
    const res = await apiRequest<{ ok: boolean; message?: string }>("/api/users", {
      method: "POST",
      body: {
        action: "add",
        username: newUsername.value.trim(),
        password: newPassword.value,
        role: newRole.value,
      },
    });
    newUsername.value = "";
    newPassword.value = "";
    feedback.value = res.message || "已新增用户";
    await loadUsers();
  } catch (err) {
    feedback.value = err instanceof Error ? err.message : String(err);
  } finally {
    busy.value = false;
  }
}

function openPwdModal(username: string) {
  pwdModalUser.value = username;
  pwdModalInput.value = "";
}

async function submitPwdModal() {
  if (!pwdModalUser.value || !pwdModalInput.value) return;
  busy.value = true;
  try {
    const res = await apiRequest<{ ok: boolean; message?: string }>("/api/users", {
      method: "POST",
      body: { action: "passwd", username: pwdModalUser.value, password: pwdModalInput.value },
    });
    feedback.value = res.message || "密码已更新";
    pwdModalUser.value = null;
  } catch (err) {
    feedback.value = err instanceof Error ? err.message : String(err);
  } finally {
    busy.value = false;
  }
}

async function toggleRole(u: UserRecord) {
  const targetRole = u.role === "admin" ? "viewer" : "admin";
  busy.value = true;
  try {
    const res = await apiRequest<{ ok: boolean; message?: string }>("/api/users", {
      method: "POST",
      body: { action: "role", username: u.username, role: targetRole },
    });
    feedback.value = res.message || "角色已更新";
    await loadUsers();
  } catch (err) {
    feedback.value = err instanceof Error ? err.message : String(err);
  } finally {
    busy.value = false;
  }
}

function openPermModal(u: UserRecord) {
  const cur = getBlogTranslateGrant(u);
  permModalUser.value = u;
  permEnabled.value = Boolean(cur?.enabled || u.capabilities?.includes(BLOG_TRANSLATE_PERM));
  permDailyLimit.value = Number(cur?.daily_limit ?? 10);
  permExpiresDate.value = cur?.expires_at ? new Date(cur.expires_at * 1000).toISOString().slice(0, 10) : "";
}

async function submitPermModal() {
  if (!permModalUser.value) return;
  busy.value = true;
  try {
    const expiresEpoch = permExpiresDate.value
      ? Math.floor(new Date(`${permExpiresDate.value}T23:59:59`).getTime() / 1000)
      : "";
    const res = await apiRequest<{ ok: boolean; message?: string }>("/api/users", {
      method: "POST",
      body: {
        action: "set_permissions",
        username: permModalUser.value.username,
        permission: BLOG_TRANSLATE_PERM,
        enabled: permEnabled.value,
        daily_limit: permDailyLimit.value,
        expires_at: expiresEpoch,
      },
    });
    feedback.value = res.message || "权限已更新";
    permModalUser.value = null;
    await loadUsers();
  } catch (err) {
    feedback.value = err instanceof Error ? err.message : String(err);
  } finally {
    busy.value = false;
  }
}

const deleteTargetUser = ref<string | null>(null);

function deleteUser(username: string) {
  deleteTargetUser.value = username;
}

async function confirmDeleteUser() {
  const username = deleteTargetUser.value;
  if (!username) return;
  deleteTargetUser.value = null;
  busy.value = true;
  try {
    const res = await apiRequest<{ ok: boolean; message?: string }>("/api/users", {
      method: "POST",
      body: { action: "delete", username },
    });
    feedback.value = res.message || "已删除用户";
    await loadUsers();
  } catch (err) {
    feedback.value = err instanceof Error ? err.message : String(err);
  } finally {
    busy.value = false;
  }
}

onMounted(() => {
  loadUsers();
});
</script>

<template>
  <div class="space-y-5 text-xs">
    <!-- Access & Session Policy (Draft -> AdminSaveBar) -->
    <section
      class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
      style="border-radius: var(--skin-radius);"
    >
      <div class="flex flex-wrap items-center justify-between gap-2">
        <h3 class="text-sm font-semibold">访问与会话策略</h3>
        <span class="px-2 py-0.5 text-[10.5px] border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-muted)]" style="border-radius: var(--skin-radius-sm);">
          配置草稿 · 需底部保存生效
        </span>
      </div>

      <button
        type="button"
        role="switch"
        :aria-checked="allowAnonymous"
        class="w-full text-left p-3.5 min-h-[56px] border border-[var(--skin-border)] bg-[var(--skin-surface-2)] hover:border-[var(--skin-accent)] transition flex items-center justify-between gap-4 cursor-pointer"
        style="border-radius: var(--skin-radius-sm);"
        @click="allowAnonymous = !allowAnonymous"
      >
        <div class="min-w-0 flex-1">
          <div class="text-sm font-semibold">归档公开访问（游客免登录）</div>
          <div class="text-[11px] text-[var(--skin-muted)] mt-0.5">
            {{ allowAnonymous ? "当前已开启：未登录游客可直接浏览归档站（修改后点击底部保存生效）" : "当前已关闭：访客需登录后方可浏览归档站（开启后点击底部保存可开放公开浏览）" }}
          </div>
        </div>
        <div class="flex items-center gap-2 shrink-0">
          <span class="hidden sm:inline font-medium text-xs">{{ allowAnonymous ? "公开浏览" : "仅登录访问" }}</span>
          <span
            class="relative inline-flex h-6 w-11 items-center rounded-full transition-colors"
            :style="{ background: allowAnonymous ? 'var(--skin-accent)' : 'var(--skin-border)' }"
          >
            <span
              class="inline-block h-4 w-4 transform rounded-full bg-white shadow transition-transform"
              :class="allowAnonymous ? 'translate-x-6' : 'translate-x-1'"
            />
          </span>
        </div>
      </button>

      <div class="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1">
        <div>
          <label class="block text-[11px] text-[var(--skin-muted)] mb-1">登录会话有效期（小时）</label>
          <input
            type="number"
            min="1"
            :value="sessionHours"
            class="w-full px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono"
            style="border-radius: var(--skin-radius-sm);"
            @input="sessionHours = Number(($event.target as HTMLInputElement).value)"
          />
        </div>
      </div>
    </section>

    <!-- Add User (single-column full-width stack on < 640px) -->
    <div
      class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
      style="border-radius: var(--skin-radius);"
    >
      <div class="flex flex-wrap items-center justify-between gap-2">
        <h3 class="text-sm font-semibold flex items-center gap-1.5">
          <UserPlus class="w-4 h-4" />
          新增用户
        </h3>
        <span class="px-2 py-0.5 text-[10.5px] border border-emerald-500/30 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400" style="border-radius: var(--skin-radius-sm);">
          下方用户操作实时生效
        </span>
      </div>
      <div class="grid grid-cols-1 sm:flex sm:flex-wrap gap-2.5 sm:gap-2">
        <input
          v-model="newUsername"
          type="text"
          placeholder="用户名"
          class="w-full sm:w-36 min-h-[42px] sm:min-h-0 px-3 py-2 sm:py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
          style="border-radius: var(--skin-radius-sm);"
        />
        <input
          v-model="newPassword"
          type="password"
          placeholder="初始密码"
          class="w-full sm:w-44 min-h-[42px] sm:min-h-0 px-3 py-2 sm:py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
          style="border-radius: var(--skin-radius-sm);"
        />
        <div class="grid grid-cols-2 sm:flex items-center gap-2">
          <select
            v-model="newRole"
            class="w-full sm:w-auto min-h-[42px] sm:min-h-0 px-2.5 py-2 sm:py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
            style="border-radius: var(--skin-radius-sm);"
          >
            <option value="viewer">访客（只读归档）</option>
            <option value="admin">管理员</option>
          </select>
          <button
            type="button"
            class="w-full sm:w-auto min-h-[42px] sm:min-h-0 px-3.5 py-2 sm:py-1.5 text-white font-medium disabled:opacity-50"
            style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
            :disabled="busy"
            @click="addUser"
          >
            创建用户
          </button>
        </div>
      </div>
      <div v-if="feedback" class="font-mono text-[11px] text-[var(--skin-accent)]">{{ feedback }}</div>
    </div>

    <!-- User List -->
    <div
      class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
      style="border-radius: var(--skin-radius);"
    >
      <div class="flex items-center justify-between gap-2">
        <h3 class="text-sm font-semibold flex items-center gap-1.5">
          <Users class="w-4 h-4" />
          账号与权限管理（{{ loadingUsers ? "加载中..." : users.length }}）
        </h3>
        <button type="button" class="px-2.5 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]" @click="loadUsers">刷新</button>
      </div>
      <div v-if="loadError" class="p-2.5 border border-rose-500/40 bg-rose-500/10 text-rose-500 flex items-center justify-between gap-2">
        <span>{{ loadError }}</span>
        <button type="button" class="underline shrink-0" @click="loadUsers">重试</button>
      </div>
      <div class="space-y-2">
        <div
          v-for="u in users"
          :key="u.username"
          class="p-3 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex flex-wrap items-center justify-between gap-2"
          style="border-radius: var(--skin-radius-sm);"
        >
          <div class="min-w-0">
            <div class="font-semibold flex items-center gap-2">
              <span>{{ u.username }}</span>
              <span class="text-[10.5px] px-2 py-0.5 rounded-full border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-muted)]">{{ u.role === "admin" ? "系统管理员" : "只读访客" }}</span>
              <span v-if="u.is_me" class="text-[10px] text-emerald-500">(当前登录)</span>
            </div>
            <div class="text-[11px] text-[var(--skin-muted)] mt-0.5">
              博客翻译权限：
              <span :class="formatBlogTranslateStatus(u).startsWith('✓') ? 'text-emerald-600 dark:text-emerald-400 font-medium' : ''">
                {{ formatBlogTranslateStatus(u) }}
              </span>
            </div>
          </div>
          <div class="w-full sm:w-auto max-w-full min-w-0 flex flex-wrap items-center gap-1.5">
            <button type="button" class="inline-flex items-center gap-1 px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)]" :disabled="busy" @click="openPwdModal(u.username)">
              <KeyRound class="w-3 h-3" />
              <span>改密</span>
            </button>
            <button v-if="!u.is_me" type="button" class="inline-flex items-center gap-1 px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)]" :disabled="busy" @click="toggleRole(u)">
              <Shield class="w-3 h-3" />
              <span>切换角色</span>
            </button>
            <button v-if="u.role !== 'admin'" type="button" class="px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)]" :disabled="busy" @click="openPermModal(u)">
              翻译权限
            </button>
            <button v-if="!u.is_me" type="button" class="inline-flex items-center px-2 py-1 border border-rose-500/30 text-rose-500 bg-[var(--skin-surface)]" :disabled="busy" @click="deleteUser(u.username)">
              <Trash2 class="w-3 h-3" />
            </button>
          </div>
        </div>
        <div v-if="loadingUsers && !users.length" class="text-[var(--skin-muted)] py-4 text-center">正在加载用户列表...</div>
        <div v-else-if="!users.length" class="text-[var(--skin-muted)] py-4 text-center">暂无用户记录</div>
      </div>
    </div>

    <!-- Password Reset Modal -->
    <Teleport to="body">
      <div v-if="pwdModalUser" class="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4" @click.self="pwdModalUser = null">
        <div class="w-full max-w-sm p-5 border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-text)] space-y-4 text-xs shadow-2xl" style="border-radius: var(--skin-radius);">
          <div class="flex items-center justify-between border-b border-[var(--skin-border)] pb-2.5">
            <h4 class="text-sm font-semibold">修改密码 · {{ pwdModalUser }}</h4>
            <button type="button" class="p-1 text-[var(--skin-muted)]" @click="pwdModalUser = null"><X class="w-4 h-4" /></button>
          </div>
          <input v-model="pwdModalInput" type="password" placeholder="输入新密码..." class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]" style="border-radius: var(--skin-radius-sm);" />
          <div class="flex justify-end gap-2">
            <button type="button" class="px-3 py-1.5 border border-[var(--skin-border)]" @click="pwdModalUser = null">取消</button>
            <button type="button" class="px-4 py-1.5 text-white" style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);" :disabled="busy" @click="submitPwdModal">确认修改</button>
          </div>
        </div>
      </div>
    </Teleport>

    <!-- Translation Permission & Expiry Modal -->
    <Teleport to="body">
      <div v-if="permModalUser" class="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4" @click.self="permModalUser = null">
        <div class="w-full max-w-sm p-5 border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-text)] space-y-4 text-xs shadow-2xl" style="border-radius: var(--skin-radius);">
          <div class="flex items-center justify-between border-b border-[var(--skin-border)] pb-2.5">
            <h4 class="text-sm font-semibold">博客翻译权限 · {{ permModalUser.username }}</h4>
            <button type="button" class="p-1 text-[var(--skin-muted)]" @click="permModalUser = null"><X class="w-4 h-4" /></button>
          </div>
          <label class="flex items-center justify-between px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] cursor-pointer" style="border-radius: var(--skin-radius-sm);">
            <span>允许触发单篇博客翻译</span>
            <input v-model="permEnabled" type="checkbox" class="accent-[var(--skin-accent)] w-4 h-4" />
          </label>
          <div>
            <label class="block text-[var(--skin-muted)] mb-1">每日翻译次数上限</label>
            <input v-model.number="permDailyLimit" type="number" min="1" max="500" class="w-full px-3 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono" style="border-radius: var(--skin-radius-sm);" />
          </div>
          <div>
            <label class="block text-[var(--skin-muted)] mb-1">权限到期日期（留空表示长期有效）</label>
            <input v-model="permExpiresDate" type="date" class="w-full px-3 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-mono" style="border-radius: var(--skin-radius-sm);" />
          </div>
          <div class="flex justify-end gap-2">
            <button type="button" class="px-3 py-1.5 border border-[var(--skin-border)]" @click="permModalUser = null">取消</button>
            <button type="button" class="px-4 py-1.5 text-white" style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);" :disabled="busy" @click="submitPermModal">保存权限</button>
          </div>
        </div>
      </div>
    </Teleport>

    <!-- Delete User Confirm Modal -->
    <Teleport to="body">
      <div
        v-if="deleteTargetUser"
        class="fixed inset-0 z-50 bg-black/55 backdrop-blur-[2px] flex items-center justify-center p-4"
        @click.self="deleteTargetUser = null"
      >
        <div
          class="w-full max-w-md border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-text)] shadow-2xl overflow-hidden text-xs"
          style="border-radius: var(--skin-radius);"
        >
          <div class="px-5 py-3.5 border-b border-[var(--skin-border)] bg-[var(--skin-surface-2)] font-semibold text-sm">
            确认删除用户
          </div>
          <div class="p-5 leading-relaxed">
            确认永久删除用户「<span class="font-mono font-semibold">{{ deleteTargetUser }}</span>」吗？该操作不可撤销。
          </div>
          <div class="px-5 py-3 border-t border-[var(--skin-border)] bg-[var(--skin-surface-2)] flex justify-end gap-2">
            <button
              type="button"
              class="px-3.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface)]"
              style="border-radius: var(--skin-radius-sm);"
              @click="deleteTargetUser = null"
            >
              取消
            </button>
            <button
              type="button"
              class="px-4 py-1.5 text-white font-medium"
              style="background: #dc2626; border-radius: var(--skin-radius-sm);"
              @click="confirmDeleteUser"
            >
              确认删除
            </button>
          </div>
        </div>
      </div>
    </Teleport>
  </div>
</template>
