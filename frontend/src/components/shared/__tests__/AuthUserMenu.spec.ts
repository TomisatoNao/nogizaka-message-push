// @ts-expect-error -- Node builtin available in Vitest runtime without @types/node
import { readFileSync } from "node:fs";
// @ts-expect-error -- Node builtin available in Vitest runtime without @types/node
import { dirname, resolve } from "node:path";
// @ts-expect-error -- Node builtin available in Vitest runtime without @types/node
import { fileURLToPath } from "node:url";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { mount } from "@vue/test-utils";
import AuthUserMenu from "@/components/shared/AuthUserMenu.vue";
import { useAuthStore } from "@/core/stores/auth";

const apiRequestMock = vi.fn();

vi.mock("@/core/api/client", () => ({
  apiRequest: (...args: unknown[]) => apiRequestMock(...args),
}));

describe("AuthUserMenu", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    apiRequestMock.mockReset();
  });

  afterEach(() => {
    document.body.innerHTML = "";
  });

  it("renders nothing when not logged in", () => {
    const wrapper = mount(AuthUserMenu);
    expect(wrapper.find(".user-pill").exists()).toBe(false);
  });

  it("renders the unified pill button and dropdown with role label", async () => {
    const authStore = useAuthStore();
    authStore.user = { username: "fulinlyh", role: "admin" } as never;

    const wrapper = mount(AuthUserMenu, { attachTo: document.body });
    const pill = wrapper.get(".user-pill");
    expect(pill.get(".user-avatar").text()).toBe("F");
    expect(pill.get(".user-name").text()).toBe("fulinlyh");
    expect(pill.get(".user-caret").text()).toBe("▾");
    expect(pill.attributes("aria-expanded")).toBe("false");

    await pill.trigger("click");
    expect(pill.attributes("aria-expanded")).toBe("true");
    expect(wrapper.get(".user-menu-name").text()).toBe("fulinlyh");
    expect(wrapper.get(".user-menu-role").text()).toBe("系统管理员");
    const items = wrapper.findAll(".user-menu-item");
    expect(items).toHaveLength(2);
    expect(items[0].text()).toContain("更改密码");
    expect(items[1].text()).toContain("退出登录");

    wrapper.unmount();
  });

  it("validates confirm password and submits all 3 fields in change-password modal", async () => {
    const authStore = useAuthStore();
    authStore.user = { username: "fulinlyh", role: "admin" } as never;
    apiRequestMock.mockResolvedValueOnce({ ok: true, message: "密码修改成功" });

    const wrapper = mount(AuthUserMenu, { attachTo: document.body });
    await wrapper.get(".user-pill").trigger("click");
    await wrapper.findAll(".user-menu-item")[0].trigger("click");

    const oldInput = document.body.querySelector<HTMLInputElement>("#authPwOld");
    const newInput = document.body.querySelector<HTMLInputElement>("#authPwNew");
    const confirmInput = document.body.querySelector<HTMLInputElement>("#authPwConfirm");
    const form = document.body.querySelector<HTMLFormElement>(".pw-form");
    expect(oldInput).not.toBeNull();
    expect(newInput).not.toBeNull();
    expect(confirmInput).not.toBeNull();
    expect(form).not.toBeNull();

    // Mismatch should block API call and show error
    oldInput!.value = "oldpass123";
    oldInput!.dispatchEvent(new Event("input"));
    newInput!.value = "newpass123";
    newInput!.dispatchEvent(new Event("input"));
    confirmInput!.value = "different123";
    confirmInput!.dispatchEvent(new Event("input"));
    form!.dispatchEvent(new Event("submit", { cancelable: true }));
    await wrapper.vm.$nextTick();

    expect(apiRequestMock).not.toHaveBeenCalled();
    expect(document.body.querySelector(".pw-msg.err")?.textContent).toContain("不一致");

    // Matching >=8 char password should submit to /api/auth/change_password
    confirmInput!.value = "newpass123";
    confirmInput!.dispatchEvent(new Event("input"));
    form!.dispatchEvent(new Event("submit", { cancelable: true }));
    await vi.waitFor(() => {
      expect(apiRequestMock).toHaveBeenCalledWith("/api/auth/change_password", {
        method: "POST",
        body: {
          old_password: "oldpass123",
          new_password: "newpass123",
          confirm_password: "newpass123",
        },
      });
      expect(document.body.querySelector(".pw-msg.ok")?.textContent).toContain("密码修改成功");
    });

    wrapper.unmount();
  });

  it("is shared by both SakamichiArchiveShell and SakamichiAdminShell with no duplicate DOM menu", () => {
    const here = dirname(fileURLToPath(import.meta.url));
    const archiveShell: string = readFileSync(
      resolve(here, "../../../skins/sakamichi/SakamichiArchiveShell.vue"),
      "utf-8",
    );
    const adminShell: string = readFileSync(
      resolve(here, "../../../skins/sakamichi/SakamichiAdminShell.vue"),
      "utf-8",
    );

    expect(archiveShell).toContain("<AuthUserMenu />");
    expect(adminShell).toContain("<AuthUserMenu />");
    expect(archiveShell).not.toContain('id="userMenuWrap"');
    expect(archiveShell).not.toContain('id="pwModal"');
  });
});
