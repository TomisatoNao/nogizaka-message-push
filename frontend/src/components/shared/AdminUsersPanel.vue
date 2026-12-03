<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { Users, UserPlus, Trash2, KeyRound, Shield } from "lucide-vue-next";
import { apiRequest } from "@/core/api/client";
import { useAdminStore } from "@/core/stores/admin";

interface UserRecord {
  username: string;
  role: string;
  is_me?: boolean;
  permission_grants?: Record<string, { enabled?: boolean; daily_limit?: number }>;
}

const store = useAdminStore();
const users = ref<UserRecord[]>([]);
const busy = ref(false);
const feedback = ref("");

const newUsername = ref("");
const newPassword = ref("");
const newRole = ref<"viewer" | "admin">("viewer");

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

async function loadUsers() {
  try {
    const res = await apiRequest<{ ok: boolean; users?: UserRecord[] }>("/api/users");
    users.value = res.users ?? [];
  } catch {
    users.value = [];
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

async function resetPassword(username: string) {
  const pwd = window.prompt(`为用户 ${username} 设置新密码：`);
  if (!pwd) return;
  busy.value = true;
  try {
    const res = await apiRequest<{ ok: boolean; message?: string }>("/api/users", {
      method: "POST",
      body: { action: "passwd", username, password: pwd },
    });
    feedback.value = res.message || "密码已更新";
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

async function grantBlogTranslate(u: UserRecord) {
  const cur = u.permission_grants?.blog_translate;
  const limitStr = window.prompt(`设置 ${u.username} 每日博客翻译配额（输入 0 关闭权限）：`, String(cur?.daily_limit ?? 10));
  if (limitStr === null) return;
  const limit = Number(limitStr);
  if (Number.isNaN(limit) || limit < 0) return;
  busy.value = true;
  try {
    const res = await apiRequest<{ ok: boolean; message?: string }>("/api/users", {
      method: "POST",
      body: {
        action: "set_permissions",
        username: u.username,
        permission: "blog_translate",
        enabled: limit > 0,
        daily_limit: limit > 0 ? limit : 10,
      },
    });
    feedback.value = res.message || "权限已更新";
    await loadUsers();
  } catch (err) {
    feedback.value = err instanceof Error ? err.message : String(err);
  } finally {
    busy.value = false;
  }
}

async function deleteUser(username: string) {
  if (!window.confirm(`确认删除用户 ${username}？`)) return;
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
    <!-- Anonymous Archive Switch -->
    <div
      class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] flex flex-wrap items-center justify-between gap-3"
      style="border-radius: var(--skin-radius);"
    >
      <div>
        <div class="text-sm font-semibold">匿名归档站访问开关</div>
        <div class="text-[11px] text-[var(--skin-muted)]">开启后访客无需登录即可浏览 `/v2/archive`（修改后需点击底部保存生效）</div>
      </div>
      <label class="inline-flex items-center gap-2 cursor-pointer">
        <span class="font-mono">{{ allowAnonymous ? "已允许匿名访问" : "需登录后访问" }}</span>
        <input v-model="allowAnonymous" type="checkbox" class="accent-[var(--skin-accent)] w-4 h-4" />
      </label>
    </div>

    <!-- Add User -->
    <div
      class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
      style="border-radius: var(--skin-radius);"
    >
      <h3 class="text-sm font-semibold flex items-center gap-1.5">
        <UserPlus class="w-4 h-4" />
        新增用户
      </h3>
      <div class="flex flex-wrap gap-2">
        <input
          v-model="newUsername"
          type="text"
          placeholder="用户名"
          class="w-36 px-3 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
          style="border-radius: var(--skin-radius-sm);"
        />
        <input
          v-model="newPassword"
          type="password"
          placeholder="初始密码"
          class="w-44 px-3 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
          style="border-radius: var(--skin-radius-sm);"
        />
        <select
          v-model="newRole"
          class="px-2.5 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
          style="border-radius: var(--skin-radius-sm);"
        >
          <option value="viewer">viewer（只读归档）</option>
          <option value="admin">admin（管理员）</option>
        </select>
        <button
          type="button"
          class="px-3.5 py-1.5 text-white font-medium disabled:opacity-50"
          style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
          :disabled="busy"
          @click="addUser"
        >
          创建用户
        </button>
      </div>
      <div v-if="feedback" class="font-mono text-[11px] text-[var(--skin-accent)]">{{ feedback }}</div>
    </div>

    <!-- User List -->
    <div
      class="p-4 border border-[var(--skin-border)] bg-[var(--skin-surface)] space-y-3"
      style="border-radius: var(--skin-radius);"
    >
      <h3 class="text-sm font-semibold flex items-center gap-1.5">
        <Users class="w-4 h-4" />
        用户列表与权限配额（{{ users.length }}）
      </h3>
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
              <span class="font-mono text-[10px] px-1.5 py-0.5 border border-[var(--skin-border)]">{{ u.role }}</span>
              <span v-if="u.is_me" class="text-[10px] text-emerald-500">(当前登录)</span>
            </div>
            <div class="text-[11px] text-[var(--skin-muted)] mt-0.5">
              博客翻译权限：
              {{ u.role === "admin" ? "管理员全权限" : u.permission_grants?.blog_translate?.enabled ? `已授权（每日 ${u.permission_grants.blog_translate.daily_limit ?? 10} 次）` : "未授权" }}
            </div>
          </div>
          <div class="flex flex-wrap items-center gap-1.5 shrink-0">
            <button type="button" class="inline-flex items-center gap-1 px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)]" :disabled="busy" @click="resetPassword(u.username)">
              <KeyRound class="w-3 h-3" />
              <span>改密</span>
            </button>
            <button
              v-if="!u.is_me"
              type="button"
              class="inline-flex items-center gap-1 px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)]"
              :disabled="busy"
              @click="toggleRole(u)"
            >
              <Shield class="w-3 h-3" />
              <span>切换角色</span>
            </button>
            <button
              v-if="u.role !== 'admin'"
              type="button"
              class="px-2 py-1 border border-[var(--skin-border)] bg-[var(--skin-surface)]"
              :disabled="busy"
              @click="grantBlogTranslate(u)"
            >
              翻译配额
            </button>
            <button
              v-if="!u.is_me"
              type="button"
              class="inline-flex items-center px-2 py-1 border border-rose-500/30 text-rose-500 bg-[var(--skin-surface)]"
              :disabled="busy"
              @click="deleteUser(u.username)"
            >
              <Trash2 class="w-3 h-3" />
            </button>
          </div>
        </div>
        <div v-if="!users.length" class="text-[var(--skin-muted)] py-4 text-center">暂无用户记录</div>
      </div>
    </div>
  </div>
</template>
