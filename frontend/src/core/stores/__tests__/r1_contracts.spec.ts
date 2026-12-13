import { beforeEach, describe, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { useAdminStore } from "@/core/stores/admin";
import { useArchiveStore } from "@/core/stores/archive";

describe("Phase R1 Backend Contract Alignment", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.restoreAllMocks();
  });

  it("writes real config.schema.json member_filter & blog_filter on channel sub-filter apply (A6)", () => {
    const store = useAdminStore();
    store.config = {
      qq_official_bots: [{ name: "main", app_id: "1001" }],
      napcat_routes: [],
      tg_bots: [],
    };
    const ch = store.channels[0];
    expect(ch).toBeTruthy();

    store.applySubFlags(
      ch.id,
      {
        push_message: true,
        push_blog: true,
        push_x: false,
        push_instagram: false,
        push_tiktok: false,
        push_tiktok_live: false,
        push_showroom: false,
        push_alert: false,
      },
      ["遠藤さくら"],
      ["nogizaka"],
    );

    const raw = (store.config.qq_official_bots as Record<string, unknown>[])[0];
    expect(raw.member_filter).toEqual(["遠藤さくら"]);
    expect(raw.blog_filter).toEqual(["nogizaka"]);
    expect(raw.members).toBeUndefined();
    expect(raw.blog_groups).toBeUndefined();
  });

  it("sends year/month for archive tags & retry_download, member for letters_sync, and is_favorite for letters/favorite (A8-A11)", async () => {
    const calls: Array<{ url: string; body: Record<string, unknown> }> = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const body = init?.body ? JSON.parse(String(init.body)) : {};
        calls.push({ url: String(input), body });
        return new Response(JSON.stringify({ ok: true, letters: [] }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }),
    );

    const store = useArchiveStore();
    store.selectedMember = "遠藤さくら";
    const msg = { id: 42, member: "遠藤さくら", published_at: "2026-11-18 12:00:00" };

    await store.saveCustomTags(msg, "自拍,日常");
    expect(calls[0].url).toContain("/api/archive/tags");
    expect(calls[0].body).toMatchObject({ id: 42, custom_tags: "自拍,日常", year: 2026, month: 11 });

    await store.retryMediaDownload(msg);
    expect(calls[1].url).toContain("/api/archive/retry_download");
    expect(calls[1].body).toMatchObject({ id: 42, year: 2026, month: 11 });

    await store.syncLetters();
    const syncCall = calls.find((c) => c.url.includes("/api/archive/letters_sync"));
    expect(syncCall?.body).toMatchObject({ member: "遠藤さくら" });

    await store.toggleLetterFavorite({ id: 7, member: "遠藤さくら", is_favorite: false });
    const favCall = calls.find((c) => c.url.includes("/api/archive/letters/favorite"));
    expect(favCall?.body).toMatchObject({ id: 7, member: "遠藤さくら", is_favorite: true });
    expect("value" in (favCall?.body ?? {})).toBe(false);
  });
});
