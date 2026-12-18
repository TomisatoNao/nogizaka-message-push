import { describe, expect, it } from "vitest";
import { archiveHref, archiveSection, archiveTabs } from "@/core/utils/archiveNavigation";

describe("archive navigation helpers", () => {
  it.each(archiveTabs)("opens the matching archive tab for $id without /v2 prefix", ({ id }) => {
    const url = new URL(archiveHref(id), "https://example.test");
    expect(url.pathname).toBe("/archive");
    expect(archiveSection(url.searchParams.get("section"))).toBe(id);
  });

  it("defaults to home for unrecognized sections", () => {
    expect(archiveSection("admin")).toBe("home");
    expect(archiveSection("recap")).toBe("home");
    expect(archiveSection("report")).toBe("home");
  });
});
