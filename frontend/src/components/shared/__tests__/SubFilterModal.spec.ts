import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { mount, type VueWrapper } from "@vue/test-utils";
import { nextTick } from "vue";
import SubFilterModal from "@/components/shared/SubFilterModal.vue";
import { useAdminStore } from "@/core/stores/admin";

describe("SubFilterModal picker & validation", () => {
  let wrapper: VueWrapper | null = null;

  beforeEach(() => {
    setActivePinia(createPinia());
  });

  afterEach(() => {
    wrapper?.unmount();
    wrapper = null;
    document.body.innerHTML = "";
  });

  function setupStore(rawBotOverrides: Record<string, unknown> = {}) {
    const store = useAdminStore();
    store.config = {
      accounts: {
        nogi_main: { group: "nogizaka46", auth: "web" },
      },
      monitor: [
        { id: "55", name: "遠藤さくら", account: "nogi_main", social: { x: "sakura_demo" } },
        { id: "56", name: "賀喜遥香", account: "nogi_main", social: { instagram: "kaki.ig" } },
      ],
      platforms: {
        x: { enabled: true, accounts: ["nogizaka46"] },
      },
      qq_official_bots: [
        {
          name: "sakamichi_bot",
          remark: "坂运群bot",
          app_id: "1001",
          push_message: true,
          push_blog: false,
          push_x: false,
          push_instagram: false,
          push_tiktok: false,
          push_tiktok_live: false,
          push_showroom: false,
          push_alert: false,
          member_filter: [],
          blog_filter: [],
          social_filter: [],
          ...rawBotOverrides,
        },
      ],
      napcat_routes: [],
      tg_bots: [],
    };
    store.openSubFilter("qq-0");
    return store;
  }

  it("allows direct checkbox selection of members and social accounts and saves to store draft", async () => {
    const store = setupStore();
    wrapper = mount(SubFilterModal, { attachTo: document.body });
    await nextTick();

    const modal = document.body.querySelector('[data-testid="sub-filter-modal"]');
    expect(modal).not.toBeNull();

    // Switch member filter to "仅指定成员" and directly check 遠藤さくら
    (modal!.querySelector('[data-testid="member-mode-selected"]') as HTMLButtonElement).click();
    await nextTick();

    // Small lists (<= 12) keep UI uncluttered by hiding search and manual-add boxes
    expect(modal!.querySelector('[data-testid="member-search-input"]')).toBeNull();
    expect(modal!.textContent).not.toContain("手动追加");

    const memberCheckboxes = Array.from(
      modal!.querySelectorAll('[data-testid="member-picker-panel"] input[type="checkbox"]'),
    ) as HTMLInputElement[];
    expect(memberCheckboxes).toHaveLength(2);
    memberCheckboxes[0].click();
    await nextTick();

    // Enable X / Twitter and select @nogizaka46 in social picker
    const pushX = modal!.querySelector('input[data-subkey="push_x"]') as HTMLInputElement;
    pushX.checked = true;
    pushX.dispatchEvent(new Event("change"));
    await nextTick();

    // Unchecked social platforms' accounts must not clutter the social picker
    expect(modal!.querySelector('[data-testid="social-mode-all"]')?.textContent).toContain("仅跟随上方成员社媒");
    (modal!.querySelector('[data-testid="social-mode-selected"]') as HTMLButtonElement).click();
    await nextTick();

    expect(modal!.querySelector('[data-testid="social-search-input"]')).toBeNull();
    expect(modal!.querySelector('[data-testid="sub-filter-preview"]')?.textContent).toContain("待勾选（至少选 1 个账号）");
    expect(modal!.querySelector('[data-testid="social-picker-panel"]')?.textContent).not.toContain("@kaki.ig");

    const socialLabels = Array.from(
      modal!.querySelectorAll('[data-testid="social-picker-panel"] label'),
    ) as HTMLLabelElement[];
    const nogiOption = socialLabels.find((l) => l.textContent?.includes("@nogizaka46"));
    expect(nogiOption).toBeDefined();
    (nogiOption!.querySelector('input[type="checkbox"]') as HTMLInputElement).click();
    await nextTick();

    const previewText = modal!.querySelector('[data-testid="sub-filter-preview"]')?.textContent ?? "";
    expect(previewText).toContain("成员消息（仅 遠藤さくら）");
    expect(previewText).toContain("X（仅 @nogizaka46）");

    (modal!.querySelector('[data-testid="sub-filter-apply"]') as HTMLButtonElement).click();
    await nextTick();

    const raw = (store.config!.qq_official_bots as Record<string, unknown>[])[0];
    expect(raw.member_filter).toEqual(["遠藤さくら"]);
    expect(raw.social_filter).toEqual(["nogizaka46"]);
    expect(raw.push_x).toBe(true);
  });

  it("blocks empty selection in selected mode and deletes blog_card_mode when reset to default", async () => {
    const store = setupStore({ push_blog: true, blog_card_mode: "card_only" });
    wrapper = mount(SubFilterModal, { attachTo: document.body });
    await nextTick();

    const modal = document.body.querySelector('[data-testid="sub-filter-modal"]')!;

    // Switch member filter to selected with 0 checked -> should block save with inline error
    (modal.querySelector('[data-testid="member-mode-selected"]') as HTMLButtonElement).click();
    await nextTick();
    (modal.querySelector('[data-testid="sub-filter-apply"]') as HTMLButtonElement).click();
    await nextTick();

    expect(modal.querySelector('[data-testid="sub-filter-error"]')?.textContent).toContain("请至少勾选 1 位成员");
    expect(store.editingChannel).not.toBeNull();

    // Switch back to all members and reset blog_card_mode from card_only to default ""
    (modal.querySelector('[data-testid="member-mode-all"]') as HTMLButtonElement).click();
    const selectEl = modal.querySelector('[data-testid="blog-card-mode-select"]') as HTMLSelectElement;
    expect(selectEl.value).toBe("card_only");
    selectEl.value = "";
    selectEl.dispatchEvent(new Event("change"));
    await nextTick();

    (modal.querySelector('[data-testid="sub-filter-apply"]') as HTMLButtonElement).click();
    await nextTick();

    const raw = (store.config!.qq_official_bots as Record<string, unknown>[])[0];
    expect(raw.blog_card_mode).toBeUndefined();
  });

  it("persists split push_tiktok_live / push_showroom, social_card_mode, and translation_mode", async () => {
    const store = setupStore({ push_x: true, push_live: false });
    wrapper = mount(SubFilterModal, { attachTo: document.body });
    await nextTick();

    const modal = document.body.querySelector('[data-testid="sub-filter-modal"]')!;
    const srCheckbox = modal.querySelector('input[data-subkey="push_showroom"]') as HTMLInputElement;
    srCheckbox.click();
    await nextTick();

    const socialCardSelect = modal.querySelector('[data-testid="social-card-mode-select"]') as HTMLSelectElement;
    socialCardSelect.value = "header_card_and_media";
    socialCardSelect.dispatchEvent(new Event("change"));

    const transSelect = modal.querySelector('[data-testid="translation-mode-select"]') as HTMLSelectElement;
    transSelect.value = "original_only";
    transSelect.dispatchEvent(new Event("change"));
    await nextTick();

    expect(modal.querySelector('[data-testid="sub-filter-preview"]')?.textContent).toContain("SHOWROOM");
    expect(modal.querySelector('[data-testid="sub-filter-preview"]')?.textContent).toContain("仅日语原文");

    (modal.querySelector('[data-testid="sub-filter-apply"]') as HTMLButtonElement).click();
    await nextTick();

    const raw = (store.config!.qq_official_bots as Record<string, unknown>[])[0];
    expect(raw.push_showroom).toBe(true);
    expect(raw.push_tiktok_live).toBe(false);
    expect(raw.push_live).toBe(true);
    expect(raw.social_card_mode).toBe("header_card_and_media");
    expect(raw.translation_mode).toBe("original_only");
  });
});
