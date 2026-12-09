import { describe, expect, it } from "vitest";
import {
  countEntriesByLevel,
  filterLogEntries,
  formatLogEntryPlain,
  inferLogLevel,
  normalizeLogLevel,
  normalizeMemoryLogEntry,
  parseFileLogLine,
} from "@/core/utils/logFormat";

describe("logFormat utility", () => {
  it("normalizes level aliases consistently", () => {
    expect(normalizeLogLevel("WARNING")).toBe("WARN");
    expect(normalizeLogLevel("warn")).toBe("WARN");
    expect(normalizeLogLevel("critical")).toBe("ERROR");
    expect(normalizeLogLevel("info")).toBe("INFO");
    expect(normalizeLogLevel("DEBUG")).toBe("DEBUG");
    expect(normalizeLogLevel("unknown")).toBeNull();
  });

  it("parses file lines with explicit [LEVEL] tags and legacy lines without level tags", () => {
    const tagged = parseFileLogLine("[2026-12-08 01:41:02] [WARNING] NapCat probe retry", "system", 0);
    expect(tagged.ts).toBe("2026-12-08 01:41:02");
    expect(tagged.level).toBe("WARN");
    expect(tagged.text).toBe("NapCat probe retry");

    const legacy = parseFileLogLine("[2026-12-08 01:41:02] ❌ upstream timeout", "system", 1);
    expect(legacy.ts).toBe("2026-12-08 01:41:02");
    expect(legacy.level).toBe("ERROR");
    expect(legacy.text).toBe("❌ upstream timeout");

    const errorFile = parseFileLogLine("[2026-12-08 01:41:02] plain stack message", "error", 2);
    expect(errorFile.level).toBe("ERROR");
  });

  it("formats audit JSONL lines into readable structured log entries", () => {
    const okLine = JSON.stringify({
      ts: "2026-12-08T01:41:02Z",
      actor: "admin",
      action: "config.save",
      target: "config.json",
      ip: "127.0.0.1",
      ok: true,
    });
    const okEntry = parseFileLogLine(okLine, "audit", 0);
    expect(okEntry.level).toBe("INFO");
    expect(okEntry.ts).toBe("2026-12-08 01:41:02");
    expect(okEntry.text).toContain("admin");
    expect(okEntry.text).toContain("config.save");
    expect(okEntry.text).toContain("127.0.0.1");

    const failLine = JSON.stringify({
      ts: "2026-12-08T01:42:00Z",
      actor: "anon",
      action: "auth.login",
      ok: false,
      reason: "bad_password",
    });
    const failEntry = parseFileLogLine(failLine, "audit", 1);
    expect(failEntry.level).toBe("WARN");
    expect(failEntry.text).toContain("bad_password");
  });

  it("normalizes memory entries, filters by level and keyword, and formats plain output", () => {
    const entries = [
      normalizeMemoryLogEntry({ seq: 1, ts: "01:00:01", level: "INFO", text: "boot ok" }),
      normalizeMemoryLogEntry({ seq: 2, ts: "01:00:02", level: "WARN", text: "NapCat retry" }),
      normalizeMemoryLogEntry({ seq: 3, ts: "01:00:03", level: "ERROR", text: "NapCat timeout" }),
      normalizeMemoryLogEntry({ seq: 4, ts: "01:00:04", level: "DEBUG", text: "poll tick" }),
    ];

    expect(countEntriesByLevel(entries)).toEqual({ ERROR: 1, WARN: 1, INFO: 1, DEBUG: 1 });
    expect(filterLogEntries(entries, { level: "ERROR", keyword: "napcat" })).toHaveLength(1);
    expect(filterLogEntries(entries, { level: "ALL", keyword: "napcat" })).toHaveLength(2);
    expect(formatLogEntryPlain(entries[2])).toBe("[01:00:03] [ERROR] NapCat timeout");
    expect(inferLogLevel("⚠️ soft warn")).toBe("WARN");

    const folded = normalizeMemoryLogEntry({ seq: 5, ts: "01:00:05", level: "WARN", text: "repeat warn", count: 4 });
    expect(folded.count).toBe(4);
    expect(formatLogEntryPlain(folded)).toBe("[01:00:05] [WARN] repeat warn (×4)");

    const single = normalizeMemoryLogEntry({ seq: 6, ts: "01:00:06", level: "INFO", text: "single", count: 1 });
    expect(single.count).toBeUndefined();
  });
});
