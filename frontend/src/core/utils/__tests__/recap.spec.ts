import { describe, expect, it } from "vitest";
import { buildRecapUrl, filterRecapMembers, todayIso } from "@/core/api/recap";

describe("recap api helpers", () => {
  it("matches the current input immediately across spaces, full-width spaces, and underscores", () => {
    const rows = [
      { key: "賀喜遥香", name: "賀喜_遥香", display: "賀喜 遥香" },
      { key: "大野愛実", name: "大野_愛実", display: "大野 愛実" },
    ];
    expect(filterRecapMembers(rows, "大野　愛")).toEqual([rows[1]]);
    expect(filterRecapMembers(rows, "賀喜_遥")).toEqual([rows[0]]);
    expect(filterRecapMembers(rows, "未找到")).toEqual([]);
    expect(filterRecapMembers(rows, "")).toEqual(rows);
  });

  it("builds a minimal query targeting /api/archive/recap and omits defaults", () => {
    const url = buildRecapUrl({
      period: "month",
      anchor: "2026-12-17",
      group: "all",
      member: "",
      q: "  ",
      wordSource: "msg",
    });
    expect(url).toBe("/api/archive/recap?period=month&anchor=2026-12-17&words=40");
  });

  it("encodes group, member, search and word source", () => {
    const url = new URL(
      buildRecapUrl({
        period: "week",
        anchor: "2026-12-17",
        group: "hinatazaka",
        member: "大野愛実",
        q: "大野",
        wordSource: "all",
        words: 20,
      }),
      "http://x",
    );
    expect(url.pathname).toBe("/api/archive/recap");
    expect(url.searchParams.get("group")).toBe("hinatazaka");
    expect(url.searchParams.get("member")).toBe("大野愛実");
    expect(url.searchParams.get("q")).toBe("大野");
    expect(url.searchParams.get("word_source")).toBe("all");
    expect(url.searchParams.get("words")).toBe("20");
  });

  it("computes today in JST", () => {
    // 2026-12-17 16:30 UTC == 2026-12-18 01:30 JST
    expect(todayIso(new Date(Date.UTC(2026, 11, 17, 16, 30)))).toBe("2026-12-18");
  });
});
