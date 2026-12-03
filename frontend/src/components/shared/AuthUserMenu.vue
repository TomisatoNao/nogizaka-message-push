<script setup lang="ts">
import { ref } from "vue";
import { User, LogOut, KeyRound, X } from "lucide-vue-next";
import { apiRequest } from "@/core/api/client";
import { useAuthStore } from "@/core/stores/auth";

const authStore = useAuthStore();
const openMenu = ref(false);
const showPwdModal = ref(false);
const oldPassword = ref("");
const newPassword = ref("");
const pwdMsg = ref<string>("");
const pwdBusy = ref(false);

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
  <div v-if="authStore.isLoggedIn" class="relative inline-flex items-center text-xs">
    <button
      type="button"
      class="inline-flex items-center gap-1 px-2 py-1.5 border border-[var(--skin-border)] bg-[var(--skin-surface-2)] text-[var(--skin-text)] hover:opacity-85 transition"
      style="border-radius: var(--skin-radius-sm);"
      @click="openMenu = !openMenu"
    >
      <User class="w-3.5 h-3.5" />
      <span class="hidden sm:inline">{{ authStore.user?.username }}</span>
    </button>

    <div
      v-if="openMenu"
      class="absolute right-0 top-full mt-2 w-40 p-1 border border-[var(--skin-border)] bg-[var(--skin-surface)] text-[var(--skin-text)] shadow-xl z-50"
      style="border-radius: var(--skin-radius-sm);"
    >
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
