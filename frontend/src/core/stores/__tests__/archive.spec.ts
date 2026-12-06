import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import {
  cleanSubscriberPlaceholder,
  formatLocalTime,
  useArchiveStore,
} from "@/core/stores/archive";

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

  it("does not drop member messages when directory key uses underscore or blog groupFilter is set", () => {
    const store = useArchiveStore();
    store.section = "messages";
    store.selectedMember = "冨里_奈央";
    store.groupFilter = "sakurazaka"; // leftover from Blogs tab
    store.messages = [
      { id: 101, member: "冨里 奈央", group: "", text: "12月メッセージ1" },
      { id: 102, member: "冨里奈央", group: "nogizaka", text: "12月メッセージ2" },
    ];
    expect(store.filteredMessages.map((m) => m.id)).toEqual([101, 102]);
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

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("strips %%% subscriber placeholders and converts UTC timestamps to local time", () => {
    expect(cleanSubscriberPlaceholder("%%%さんはもうおやつ食べた？")).toBe("さんはもうおやつ食べた？");
    expect(cleanSubscriberPlaceholder("%%%桑已经吃过点心了吗？")).toBe("桑已经吃过点心了吗？");
    const formatted = formatLocalTime("2026-12-03T09:32:36Z");
    expect(formatted).toMatch(/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$/);
    expect(formatted.includes("Z")).toBe(false);
    expect(formatLocalTime("2026-12-03 18:10")).toBe("2026-12-03 18:10");
  });

  it("loads gallery members once without redundant refetches and keeps existing list on error", async () => {
    let membersCalls = 0;
    let yearsShouldFail = false;

    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.startsWith("/api/archive/gallery_members")) {
        membersCalls += 1;
        return new Response(
          JSON.stringify({
            ok: true,
            members: [
              {
                name: "与田 祐希",
                group: "乃木坂46",
                blog_photos: 10,
                msg_photos: 5,
                total_photos: 15,
              },
            ],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.startsWith("/api/archive/gallery_years")) {
        if (yearsShouldFail) {
          return new Response(JSON.stringify({ ok: false, error: "boom" }), {
            status: 500,
            headers: { "Content-Type": "application/json" },
          });
        }
        return new Response(
          JSON.stringify({ ok: true, years: [{ year: "2025", count: 15 }] }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response(JSON.stringify({ ok: true }), { status: 200 });
    });

    vi.stubGlobal("fetch", fetchMock);

    const store = useArchiveStore();
    await store.loadGalleryMeta();
    expect(membersCalls).toBe(1);
    expect(store.galleryMembers).toHaveLength(1);
    expect(store.galleryMembers[0].name).toBe("与田 祐希");
    expect(store.galleryMembersLoading).toBe(false);
    expect(store.galleryYears).toEqual([{ year: "2025", count: 15 }]);

    store.gallerySource = "blog";
    await store.loadGalleryMeta();
    expect(membersCalls).toBe(1);

    yearsShouldFail = true;
    await store.loadGalleryMeta();
    expect(membersCalls).toBe(1);
    expect(store.galleryMembers).toHaveLength(1);
    expect(store.galleryMembersLoading).toBe(false);
  });

  it("fetches blog detail when summary lacks body_html and preserves raw formatting/media fields", async () => {
    let detailCalls = 0;
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/api/archive/blogs?id=17804")) {
        detailCalls += 1;
        return new Response(
          JSON.stringify({
            ok: true,
            post: {
              id: 17804,
              title: "テスト",
              member_name: "中元 日芽香",
              group_name: "乃木坂46",
              published_at: "2011-11-21 22:59",
              body_text: "本文",
              body_html: "<p>本文<br><img src='https://example.com/01.gif'></p>",
              content_json: JSON.stringify([{ type: "text", jp: "本文", zh: "正文" }]),
              images_json: JSON.stringify(["https://example.com/01.gif", "https://example.com/02.jpg"]),
              image_paths_json: JSON.stringify(["data/blog_images/17804/02_hq.jpg"]),
              resolved_images: ["/api/archive/blog_media/17804/02_hq.jpg"],
            },
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response(JSON.stringify({ ok: false }), { status: 404 });
    });

    vi.stubGlobal("fetch", fetchMock);

    const store = useArchiveStore();
    await store.openBlogDetail({
      id: 17804,
      title: "テスト",
      member: "中元 日芽香",
      group: "乃木坂46",
      published_at: "2011-11-21 22:59",
      body_text: "本文",
    });

    expect(detailCalls).toBe(1);
    expect(store.activeBlog?.body_html).toContain("<br>");
    expect(store.activeBlog?.content_json).toContain("正文");
    expect(store.activeBlog?.images_json).toContain("01.gif");
    expect(store.activeBlog?.image_paths_json).toContain("02_hq.jpg");
    expect(store.activeBlog?.resolved_images).toEqual(["/api/archive/blog_media/17804/02_hq.jpg"]);

    await store.openBlogDetail(store.activeBlog!);
    expect(detailCalls).toBe(1);
  });
});
