import type { Router } from "vue-router";
import { useAdminStore } from "@/core/stores/admin";
import { useAuthStore } from "@/core/stores/auth";
import { useSkinStore } from "@/core/stores/skin";
import { getPrototypeRuntimeState, setPrototypeRuntimeState } from "./mockInterceptor";
import type { ProtoMessage, PrototypeAction } from "./types";

function postToParent(msg: ProtoMessage) {
  if (typeof window === "undefined" || window.parent === window) return;
  window.parent.postMessage(msg, window.location.origin);
}

function queryFirstVisible(selector: string): HTMLElement | null {
  const parts = selector.split(",").map((s) => s.trim()).filter(Boolean);
  for (const part of parts) {
    const nodes = Array.from(document.querySelectorAll<HTMLElement>(part));
    for (const el of nodes) {
      if (!el.classList.contains("hidden")) return el;
    }
    if (nodes[0]) return nodes[0];
  }
  return null;
}

function findButtonByText(patternStr: string): HTMLElement | null {
  const terms = patternStr.split("|").map((s) => s.trim()).filter(Boolean);
  const candidates = Array.from(
    document.querySelectorAll<HTMLElement>("main button, [role='tabpanel'] button, .sk-admin-main button"),
  ).filter((el) => {
    const txt = (el.textContent || "").trim();
    if (!txt || el.offsetParent === null) return false;
    return !(el as HTMLButtonElement).disabled;
  });

  for (const term of terms) {
    const exact = candidates.find((el) => (el.textContent || "").trim() === term);
    if (exact) return exact;
    const match = candidates.find((el) => (el.textContent || "").trim().includes(term));
    if (match) return match;
  }
  return null;
}

async function waitFor<T>(fn: () => T | null, timeoutMs = 1500): Promise<T | null> {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    const found = fn();
    if (found) return found;
    await new Promise((r) => window.setTimeout(r, 80));
  }
  return null;
}

async function executeAction(action: PrototypeAction): Promise<{ ok: boolean; message?: string }> {
  const adminStore = useAdminStore();
  const skinStore = useSkinStore();

  if (action.kind === "skin-preview") {
    if (skinStore.isPreviewing) {
      await skinStore.exitPreview();
      return { ok: true, message: "已退出主题预览条" };
    }
    await skinStore.startPreview(action.target || "tokyo-zine");
    return { ok: true, message: "已开启顶部主题预览横幅" };
  }

  if (action.kind === "auth-modal") {
    const pill = await waitFor(() => queryFirstVisible(".user-pill, [aria-haspopup='menu']"));
    if (!pill) return { ok: false, message: "当前角色未显示用户菜单（请切到管理员或访客）" };
    pill.click();
    await new Promise((r) => window.setTimeout(r, 80));
    const pwItem = Array.from(document.querySelectorAll<HTMLElement>(".user-menu-item, [role='menuitem']"))
      .find((el) => (el.textContent || "").includes("密码"));
    if (pwItem) {
      pwItem.click();
      return { ok: true, message: "已打开修改密码弹窗" };
    }
    return { ok: true, message: "已展开用户菜单" };
  }

  if (action.kind === "login-error") {
    const btn = await waitFor(() => queryFirstVisible(".sk-auth-submit, form button[type='submit']"));
    if (!btn) return { ok: false, message: "未找到登录提交按钮" };
    btn.click();
    return { ok: true, message: "已触发表单错误提示态" };
  }

  if (action.kind === "admin-modal") {
    if (action.target === "open-create-channel") {
      adminStore.openCreateChannel("napcat_routes");
      return { ok: true, message: "已打开新增通道弹窗" };
    }
    if (action.target === "open-sub-filter") {
      const first = adminStore.channels[0];
      if (!first) return { ok: false, message: "当前空态无通道可编辑过滤" };
      adminStore.openSubFilter(first.id);
      return { ok: true, message: `已打开「${first.name}」订阅过滤弹窗` };
    }
    if (action.target === "dirty-bar") {
      if (!adminStore.config) {
        return { ok: false, message: "配置尚未加载" };
      }
      const polling = (adminStore.config.polling as Record<string, unknown>) || {};
      adminStore.config.polling = {
        ...polling,
        interval_sec: Number(polling.interval_sec || 120) === 120 ? 125 : 120,
      };
      return { ok: true, message: "已制造草稿差异，底部 AdminSaveBar 已显示" };
    }
    if (action.target?.startsWith("btn-text:")) {
      const pattern = action.target.slice("btn-text:".length);
      const btn = await waitFor(() => findButtonByText(pattern), 1800);
      if (!btn) return { ok: false, message: `未在当前视图找到匹配按钮：${pattern}` };
      btn.click();
      return { ok: true, message: `已触发「${(btn.textContent || "").trim().slice(0, 16)}」` };
    }
  }

  if (action.kind === "dom-click") {
    if (action.target === "command-palette") {
      window.dispatchEvent(new CustomEvent("sk:open-command-palette"));
      return { ok: true, message: "已打开全局命令面板 (Ctrl+K)" };
    }
  }

  if (action.kind === "archive-modal" || action.kind === "recap-modal" || action.kind === "dom-click") {
    if (!action.target) return { ok: false, message: "未配置目标选择器" };
    const el = await waitFor(() => queryFirstVisible(action.target!), 1800);
    if (!el) return { ok: false, message: `未找到目标元素：${action.target}` };
    el.click();
    return { ok: true, message: `已触发「${action.label}」` };
  }

  return { ok: false, message: "未知动作类型" };
}

export function installPrototypeBridge(router: Router): void {
  const skinStore = useSkinStore();
  const authStore = useAuthStore();
  const adminStore = useAdminStore();

  const emitSync = () => {
    const route = `${window.location.pathname}${window.location.search}${window.location.hash}`;
    postToParent({ type: "proto:sync", route, theme: skinStore.colorScheme });
  };

  window.addEventListener("message", async (ev: MessageEvent<ProtoMessage>) => {
    if (ev.origin !== window.location.origin) return;
    const data = ev.data;
    if (!data || typeof data !== "object" || !("type" in data)) return;

    if (data.type === "proto:navigate") {
      const raw = data.route;
      const [pathWithQuery, hashPart] = raw.split("#");
      const targetUrl = new URL(pathWithQuery, window.location.origin);
      const section = targetUrl.searchParams.get("section") || hashPart || "";
      if (targetUrl.pathname === "/archive" && window.location.pathname === "/archive" && section) {
        const navBtn = document.querySelector<HTMLElement>(`#topNavDesktop [data-nav="${section}"], [data-nav="${section}"]`);
        window.history.replaceState(window.history.state, "", `/archive?section=${encodeURIComponent(section)}&__proto=1`);
        if (navBtn) {
          navBtn.click();
          emitSync();
          return;
        }
      }
      const sep = pathWithQuery.includes("?") ? "&" : "?";
      const targetHash = hashPart ? `#${hashPart}` : "";
      const nextUrl = `${pathWithQuery}${sep}__proto=1${targetHash}`;
      await router.replace(nextUrl);
      if (section && window.location.pathname === "/archive") {
        window.setTimeout(() => {
          document.querySelector<HTMLElement>(`#topNavDesktop [data-nav="${section}"]`)?.click();
        }, 120);
      }
      emitSync();
      return;
    }

    if (data.type === "proto:set-theme") {
      await skinStore.setColorScheme(data.theme);
      emitSync();
      return;
    }

    if (data.type === "proto:set-state") {
      const prev = getPrototypeRuntimeState();
      setPrototypeRuntimeState({ scenario: data.scenario, role: data.role });

      if (data.scenario === "preview") {
        await skinStore.startPreview("tokyo-zine");
      } else if (prev.scenario === "preview" && skinStore.isPreviewing) {
        await skinStore.exitPreview();
      }

      if (data.role !== prev.role) {
        authStore.loaded = false;
        await authStore.fetchMe();
      }

      if (data.scenario === "dirty" && window.location.pathname === "/admin") {
        if (!adminStore.config) await adminStore.loadOverview();
        if (adminStore.config) {
          const polling = (adminStore.config.polling as Record<string, unknown>) || {};
          adminStore.config.polling = {
            ...polling,
            interval_sec: Number(polling.interval_sec || 120) === 120 ? 125 : 120,
          };
        }
        emitSync();
        return;
      }

      if (data.scenario !== prev.scenario || data.role !== prev.role) {
        const cur = `${window.location.pathname}${window.location.search}${window.location.hash}`;
        window.location.replace(cur.includes("__proto=1") ? cur : `${window.location.pathname}?__proto=1${window.location.hash}`);
      }
      return;
    }

    if (data.type === "proto:trigger-action") {
      const res = await executeAction(data.action);
      postToParent({
        type: "proto:action-result",
        actionId: data.action.id,
        ok: res.ok,
        message: res.message,
      });
    }
  });

  router.afterEach(() => {
    window.setTimeout(emitSync, 50);
  });

  window.setTimeout(() => {
    const route = `${window.location.pathname}${window.location.search}${window.location.hash}`;
    postToParent({ type: "proto:ready", route, theme: skinStore.colorScheme });
  }, 60);
}
