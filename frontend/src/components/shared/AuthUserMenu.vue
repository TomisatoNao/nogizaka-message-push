<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from "vue";
import { KeyRound, LogOut } from "lucide-vue-next";
import { apiRequest } from "@/core/api/client";
import { useAuthStore } from "@/core/stores/auth";
import BaseModal from "@/components/shared/BaseModal.vue";

const authStore = useAuthStore();
const menuRoot = ref<HTMLElement | null>(null);
const pillRef = ref<HTMLButtonElement | null>(null);
const menuRef = ref<HTMLElement | null>(null);
const oldPwdInput = ref<HTMLInputElement | null>(null);
const openMenu = ref(false);
const showPwdModal = ref(false);
const oldPassword = ref("");
const newPassword = ref("");
const confirmPassword = ref("");
const pwdMsg = ref<string>("");
const pwdOk = ref(false);
const pwdBusy = ref(false);
let closeTimer: ReturnType<typeof setTimeout> | null = null;

const avatarLetter = computed(() => (authStore.user?.username || "A").slice(0, 1).toUpperCase());

const roleLabel = computed(() => {
  const r = authStore.user?.role;
  if (r === "admin") return "系统管理员";
  if (r === "viewer") return "只读访客";
  return r || "已登录";
});

function clearCloseTimer() {
  if (closeTimer) {
    clearTimeout(closeTimer);
    closeTimer = null;
  }
}

function closePasswordModal() {
  clearCloseTimer();
  showPwdModal.value = false;
}

function openPasswordModal() {
  openMenu.value = false;
  clearCloseTimer();
  oldPassword.value = "";
  newPassword.value = "";
  confirmPassword.value = "";
  pwdMsg.value = "";
  pwdOk.value = false;
  showPwdModal.value = true;
  void nextTick(() => {
    oldPwdInput.value?.focus();
  });
}

function onKeydown(e: KeyboardEvent) {
  if (e.key === "Escape") {
    const hadMenuOpen = openMenu.value;
    openMenu.value = false;
    if (showPwdModal.value) {
      closePasswordModal();
    } else if (hadMenuOpen) {
      pillRef.value?.focus();
    }
    return;
  }
  if (!openMenu.value || showPwdModal.value) return;
  if (e.key === "ArrowDown" || e.key === "ArrowUp") {
    const items = Array.from(menuRef.value?.querySelectorAll<HTMLButtonElement>(".user-menu-item") ?? []);
    if (!items.length) return;
    e.preventDefault();
    const cur = items.indexOf(document.activeElement as HTMLButtonElement);
    const next =
      e.key === "ArrowDown"
        ? (cur + 1 + items.length) % items.length
        : (cur - 1 + items.length) % items.length;
    items[next]?.focus();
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
  clearCloseTimer();
  window.removeEventListener("keydown", onKeydown);
  document.removeEventListener("click", onDocClick);
});

async function doLogout() {
  openMenu.value = false;
  try {
    localStorage.removeItem("sakamichi_time_spa_home_v1");
  } catch {
    // Ignore storage access errors in restricted browsers.
  }
  await authStore.logout();
  if (window.location.pathname.startsWith("/admin")) {
    window.location.href = "/login";
  } else {
    window.location.reload();
  }
}

async function submitPassword() {
  if (!oldPassword.value || !newPassword.value) {
    pwdOk.value = false;
    pwdMsg.value = "请填写当前密码与新密码";
    return;
  }
  if (newPassword.value.length < 8) {
    pwdOk.value = false;
    pwdMsg.value = "新密码至少 8 位";
    return;
  }
  if (newPassword.value !== confirmPassword.value) {
    pwdOk.value = false;
    pwdMsg.value = "两次输入的新密码不一致";
    return;
  }
  pwdBusy.value = true;
  pwdMsg.value = "";
  pwdOk.value = false;
  try {
    const res = await apiRequest<{ message?: string }>("/api/auth/change_password", {
      method: "POST",
      body: {
        old_password: oldPassword.value,
        new_password: newPassword.value,
        confirm_password: confirmPassword.value,
      },
    });
    pwdOk.value = true;
    pwdMsg.value = res?.message || "密码修改成功";
    oldPassword.value = "";
    newPassword.value = "";
    confirmPassword.value = "";
    clearCloseTimer();
    closeTimer = setTimeout(() => {
      showPwdModal.value = false;
      closeTimer = null;
    }, 900);
  } catch (err) {
    pwdOk.value = false;
    pwdMsg.value = err instanceof Error ? err.message : String(err);
  } finally {
    pwdBusy.value = false;
  }
}
</script>

<template>
  <div v-if="authStore.isLoggedIn" ref="menuRoot" class="user-menu-wrap">
    <button
      ref="pillRef"
      type="button"
      class="user-pill"
      aria-haspopup="menu"
      :aria-expanded="openMenu ? 'true' : 'false'"
      title="账号菜单（更改密码 / 退出登录）"
      @click="openMenu = !openMenu"
    >
      <span class="user-avatar" aria-hidden="true">{{ avatarLetter }}</span>
      <span class="user-name">{{ authStore.user?.username }}</span>
      <span class="user-caret" aria-hidden="true">▾</span>
    </button>

    <div v-if="openMenu" ref="menuRef" class="user-menu" role="menu">
      <div class="user-menu-hd">
        <div class="user-menu-name">{{ authStore.user?.username }}</div>
        <div class="user-menu-role">{{ roleLabel }}</div>
      </div>
      <button type="button" class="user-menu-item" role="menuitem" @click="openPasswordModal">
        <KeyRound :size="14" class="shrink-0" aria-hidden="true" />
        <span>更改密码</span>
      </button>
      <button type="button" class="user-menu-item danger" role="menuitem" @click="doLogout">
        <LogOut :size="14" class="shrink-0" aria-hidden="true" />
        <span>退出登录</span>
      </button>
    </div>

    <BaseModal
      :open="showPwdModal"
      title="更改登录密码"
      subtitle="账号安全"
      size="sm"
      z-class="z-[60]"
      panel-class="pw-card"
      @close="closePasswordModal"
    >
      <form class="pw-form" @submit.prevent="submitPassword">
        <div class="pw-field">
          <label for="authPwOld">当前密码</label>
          <input
            id="authPwOld"
            ref="oldPwdInput"
            v-model="oldPassword"
            type="password"
            autocomplete="current-password"
            required
            placeholder="请输入当前密码"
          />
        </div>
        <div class="pw-field">
          <label for="authPwNew">新密码</label>
          <input
            id="authPwNew"
            v-model="newPassword"
            type="password"
            autocomplete="new-password"
            required
            minlength="8"
            placeholder="请输入新密码（至少 8 位）"
          />
        </div>
        <div class="pw-field">
          <label for="authPwConfirm">确认新密码</label>
          <input
            id="authPwConfirm"
            v-model="confirmPassword"
            type="password"
            autocomplete="new-password"
            required
            minlength="8"
            placeholder="再次输入新密码"
          />
        </div>
        <div v-if="pwdMsg" class="pw-msg" :class="pwdOk ? 'ok' : 'err'">{{ pwdMsg }}</div>
        <div class="pw-actions">
          <button type="button" class="btn-ghost" @click="closePasswordModal">取消</button>
          <button type="submit" class="btn-primary" :disabled="pwdBusy">
            {{ pwdBusy ? "提交中…" : "确认修改" }}
          </button>
        </div>
      </form>
    </BaseModal>
  </div>
</template>

<style>
/* Zero-specificity token defaults for non-sakamichi skins (e.g. editorial & custom themes).
   html[data-skin="sakamichi"] rules in sakamichi.css override these cleanly. */
:where(.user-menu-wrap) {
  position: relative;
  display: inline-flex;
  align-items: center;
}
:where(.user-pill) {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 4px 10px 4px 5px;
  border-radius: var(--skin-radius-sm, 999px);
  border: 1px solid var(--skin-border);
  background: var(--skin-surface-2);
  color: var(--skin-text);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  transition: border-color 0.15s, background 0.15s, opacity 0.15s;
}
:where(.user-pill:hover) {
  border-color: var(--skin-accent);
  background: var(--skin-surface);
}
:where(.user-avatar) {
  width: 22px;
  height: 22px;
  border-radius: 999px;
  background: var(--skin-accent);
  color: var(--skin-accent-fg, #fff);
  font-weight: 700;
  font-size: 11px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}
:where(.user-caret) {
  font-size: 10px;
  opacity: 0.65;
  margin-left: -2px;
}
:where(.user-menu) {
  position: absolute;
  top: calc(100% + 8px);
  right: 0;
  min-width: 176px;
  padding: 6px;
  border-radius: var(--skin-radius-sm, 14px);
  border: 1px solid var(--skin-border);
  background: var(--skin-surface);
  color: var(--skin-text);
  box-shadow: 0 14px 36px rgba(15, 12, 24, 0.18);
  z-index: var(--z-user-menu, 49);
  display: flex;
  flex-direction: column;
  gap: 2px;
}
:where(.user-menu-hd) {
  padding: 8px 10px 9px;
  border-bottom: 1px solid var(--skin-border);
  margin-bottom: 4px;
}
:where(.user-menu-name) {
  font-size: 13px;
  font-weight: 700;
  color: var(--skin-text);
  word-break: break-all;
}
:where(.user-menu-role) {
  font-size: 11px;
  color: var(--skin-muted);
  margin-top: 2px;
}
:where(.user-menu-item) {
  width: 100%;
  display: inline-flex;
  align-items: center;
  gap: 8px;
  text-align: left;
  border: 0;
  background: transparent;
  color: var(--skin-text);
  font-size: 13px;
  font-weight: 500;
  padding: 9px 10px;
  border-radius: var(--skin-radius-sm, 9px);
  cursor: pointer;
  transition: background 0.14s;
}
:where(.user-menu-item:hover) {
  background: var(--skin-surface-2);
}
:where(.user-menu-item.danger) {
  color: #b91c1c;
}
html[data-theme="dark"] :where(.user-menu-item.danger) {
  color: #fca5a5;
}
:where(.modal-mask) {
  position: fixed;
  inset: 0;
  z-index: 70;
  background: rgba(15, 12, 24, 0.72);
  backdrop-filter: blur(6px);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 20px;
}
:where(.modal-card.pw-card) {
  width: 100%;
  max-width: 420px;
  background: var(--skin-surface);
  color: var(--skin-text);
  border: 1px solid var(--skin-border);
  border-radius: var(--skin-radius, 16px);
  box-shadow: 0 24px 64px rgba(0, 0, 0, 0.35);
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
:where(.pw-card .modal-head) {
  padding: 18px 22px;
  border-bottom: 1px solid var(--skin-border);
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 14px;
}
:where(.pw-card .modal-kicker) {
  font-size: 12px;
  color: var(--skin-muted);
  margin-bottom: 4px;
}
:where(.pw-card .modal-title) {
  margin: 0;
  font-size: 18px;
  font-weight: 700;
  line-height: 1.35;
}
:where(.pw-card .icon-btn) {
  width: 34px;
  height: 34px;
  border-radius: var(--skin-radius-sm, 10px);
  border: 1px solid var(--skin-border);
  background: var(--skin-surface-2);
  color: var(--skin-text);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
}
:where(.pw-form) {
  padding: 18px 22px 22px;
  display: flex;
  flex-direction: column;
  gap: 14px;
}
:where(.pw-field) {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
:where(.pw-field label) {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--skin-text);
}
:where(.pw-field input) {
  width: 100%;
  min-height: 40px;
  padding: 8px 12px;
  border-radius: var(--skin-radius-sm, 10px);
  border: 1px solid var(--skin-border);
  background: var(--skin-surface-2);
  color: var(--skin-text);
  font-size: 14px;
  outline: none;
}
:where(.pw-field input:focus) {
  border-color: var(--skin-accent);
  background: var(--skin-surface);
}
:where(.pw-msg) {
  font-size: 12.5px;
  padding: 9px 12px;
  border-radius: var(--skin-radius-sm, 10px);
}
:where(.pw-msg.err) {
  background: rgba(220, 38, 38, 0.1);
  color: #b91c1c;
  border: 1px solid rgba(220, 38, 38, 0.25);
}
html[data-theme="dark"] :where(.pw-msg.err) {
  color: #fca5a5;
}
:where(.pw-msg.ok) {
  background: rgba(16, 185, 129, 0.12);
  color: #047857;
  border: 1px solid rgba(16, 185, 129, 0.28);
}
html[data-theme="dark"] :where(.pw-msg.ok) {
  color: #6ee7b7;
}
:where(.pw-actions) {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  padding-top: 4px;
}
:where(.pw-actions .btn-ghost) {
  border: 1px solid var(--skin-border);
  background: var(--skin-surface-2);
  color: var(--skin-text);
  font-size: 13px;
  font-weight: 600;
  padding: 8px 16px;
  border-radius: var(--skin-radius-sm, 10px);
  cursor: pointer;
}
:where(.pw-actions .btn-primary) {
  border: 0;
  background: var(--skin-accent);
  color: var(--skin-accent-fg, #fff);
  font-size: 13px;
  font-weight: 600;
  padding: 8px 16px;
  border-radius: var(--skin-radius-sm, 10px);
  cursor: pointer;
}
:where(.pw-actions .btn-primary:disabled) {
  opacity: 0.6;
  cursor: not-allowed;
}
</style>
