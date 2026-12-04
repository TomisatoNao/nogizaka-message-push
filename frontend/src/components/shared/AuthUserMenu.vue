<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { LogOut, KeyRound, X } from "lucide-vue-next";
import { apiRequest } from "@/core/api/client";
import { useAuthStore } from "@/core/stores/auth";

const authStore = useAuthStore();
const menuRoot = ref<HTMLElement | null>(null);
const openMenu = ref(false);
const showPwdModal = ref(false);
const oldPassword = ref("");
const newPassword = ref("");
const pwdMsg = ref<string>("");
const pwdBusy = ref(false);

const roleLabel = computed(() => {
  const r = authStore.user?.role;
  if (r === "admin") return "系统管理员";
  if (r === "viewer") return "只读访客";
  return r || "";
});

function onKeydown(e: KeyboardEvent) {
  if (e.key === "Escape") {
    openMenu.value = false;
    showPwdModal.value = false;
  }
}

function onDocClick(e: MouseEvent) {
  if (openMenu.value && menuRoot.value && !menuRoot.value.contains(e.target as Node)) {
    openMenu.value = false;
  }
}

onMounted(() => {
  window.addEventListener("keydown", onKeydown);
  document.addEventListener("click", onDocClick);
});

onBeforeUnmount(() => {
  window.removeEventListener("keydown", onKeydown);
  document.removeEventListener("click", onDocClick);
});

async function doLogout() {
  openMenu.value = false;
  const ok = await authStore.logout();
  if (ok) window.location.href = "/login";
}

async function submitPassword() {
  if (!oldPassword.value || !newPassword.value) {
    pwdMsg.value = "请填写原密码与新密码";
    return;
  }
  pwdBusy.value = true;
  pwdMsg.value = "";
  try {
    await apiRequest("/api/auth/change_password", {
      method: "POST",
      body: { old_password: oldPassword.value, new_password: newPassword.value },
    });
    pwdMsg.value = "密码修改成功";
    oldPassword.value = "";
    newPassword.value = "";
    setTimeout(() => { showPwdModal.value = false; }, 800);
  } catch (err) {
    pwdMsg.value = err instanceof Error ? err.message : String(err);
  } finally {
    pwdBusy.value = false;
  }
}
</script>

<template>
  <div v-if="authStore.isLoggedIn" ref="menuRoot" class="relative inline-flex items-center text-xs">
    <button
      type="button"
      class="inline-flex items-center gap-1.5 pl-1.5 pr-2.5 h-9 rounded-full border border-[var(--skin-border)] bg-[var(--skin-surface-2)]/85 text-[var(--skin-text)] hover:border-[var(--skin-accent)] transition"
      @click="openMenu = !openMenu"
    >
      <span
        class="w-6 h-6 rounded-full text-white text-[11px] font-bold inline-flex items-center justify-center shrink-0 uppercase"
        style="background: var(--skin-accent);"
      >
        {{ (authStore.user?.username || "U").slice(0, 1) }}
      </span>
      <span class="hidden sm:inline font-medium max-w-[96px] truncate">{{ authStore.user?.username }}</span>
    </button>

    <div
      v-if="openMenu"
      class="absolute right-0 top-full mt-2 w-44 p-1 border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-text)] shadow-xl z-50"
      style="border-radius: var(--skin-radius-sm);"
    >
      <div v-if="roleLabel" class="px-2.5 py-1.5 border-b border-[var(--skin-border)] text-[10px] text-[var(--skin-muted)]">
        {{ authStore.user?.username }} · {{ roleLabel }}
      </div>
      <button
        type="button"
        class="w-full text-left px-2.5 py-1.5 hover:bg-[var(--skin-surface-2)] flex items-center gap-2"
        @click="openMenu = false; showPwdModal = true"
      >
        <KeyRound class="w-3.5 h-3.5" />
        <span>修改密码</span>
      </button>
      <button
        type="button"
        class="w-full text-left px-2.5 py-1.5 hover:bg-[var(--skin-surface-2)] text-red-500 flex items-center gap-2"
        @click="doLogout"
      >
        <LogOut class="w-3.5 h-3.5" />
        <span>退出登录</span>
      </button>
    </div>

    <Teleport to="body">
      <div
        v-if="showPwdModal"
        class="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4"
        role="dialog"
        aria-modal="true"
        @click.self="showPwdModal = false"
      >
        <div
          class="w-full max-w-sm border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-text)] p-5 space-y-3 shadow-2xl text-xs"
          style="border-radius: var(--skin-radius);"
        >
          <div class="flex items-center justify-between border-b border-[var(--skin-border)] pb-2">
            <h3 class="text-sm font-semibold">修改个人密码</h3>
            <button type="button" class="p-1 text-[var(--skin-muted)]" @click="showPwdModal = false">
              <X class="w-4 h-4" />
            </button>
          </div>
          <input
            v-model="oldPassword"
            type="password"
            placeholder="原密码"
            class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
            style="border-radius: var(--skin-radius-sm);"
          />
          <input
            v-model="newPassword"
            type="password"
            placeholder="新密码（至少 8 位）"
            class="w-full px-3 py-2 border border-[var(--skin-border)] bg-[var(--skin-surface-2)]"
            style="border-radius: var(--skin-radius-sm);"
          />
          <div v-if="pwdMsg" class="text-[11px] text-[var(--skin-muted)]">{{ pwdMsg }}</div>
          <div class="flex justify-end gap-2 pt-1">
            <button type="button" class="px-3 py-1.5 border border-[var(--skin-border)]" @click="showPwdModal = false">取消</button>
            <button
              type="button"
              class="px-4 py-1.5 text-white font-medium"
              style="background: var(--skin-accent); border-radius: var(--skin-radius-sm);"
              :disabled="pwdBusy"
              @click="submitPassword"
            >
              确认修改
            </button>
          </div>
        </div>
      </div>
    </Teleport>
  </div>
</template>
