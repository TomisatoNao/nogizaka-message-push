import { beforeEach, describe, expect, it } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { useArchiveStore } from "@/core/stores/archive";

describe("useArchiveStore", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
  });

  it("filters messages by group and search keyword", () => {
    const store = useArchiveStore();
    store.messages = [
      { id: 1, member: "冨里 奈央", group: "nogizaka", text: "空が綺麗", translated_text: "天空很漂亮" },
      { id: 2, member: "谷口 愛季", group: "sakurazaka", text: "ブログ更新", translated_text: "博客更新" },
    ];

    store.groupFilter = "nogizaka";
    expect(store.filteredMessages.map((m) => m.id)).toEqual([1]);

    store.groupFilter = "all";
    store.searchQuery = "博客";
    expect(store.filteredMessages.map((m) => m.id)).toEqual([2]);
  });

  it("cycles lightbox items cleanly and closes", () => {
    const store = useArchiveStore();
    store.openLightbox([{ url: "/a.jpg" }, { url: "/b.jpg" }], 0);
    expect(store.currentLightboxItem?.url).toBe("/a.jpg");
    store.stepLightbox(1);
    expect(store.currentLightboxItem?.url).toBe("/b.jpg");
    store.stepLightbox(1);
    expect(store.currentLightboxItem?.url).toBe("/a.jpg");
    store.closeLightbox();
    expect(store.currentLightboxItem).toBeNull();
  });
});
