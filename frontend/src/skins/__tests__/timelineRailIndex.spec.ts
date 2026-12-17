// @ts-expect-error -- Node builtin available in Vitest runtime without @types/node
import { readFileSync } from "node:fs";
// @ts-expect-error -- Node builtin available in Vitest runtime without @types/node
import { dirname, resolve } from "node:path";
// @ts-expect-error -- Node builtin available in Vitest runtime without @types/node
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

const here = dirname(fileURLToPath(import.meta.url));
const sakamichiEngineSource: string = readFileSync(resolve(here, "../sakamichi/sakamichiEngine.js"), "utf-8");
const sakamichiCssSource: string = readFileSync(resolve(here, "../sakamichi/styles/sakamichi.css"), "utf-8");

describe("Timeline rail full-month index & on-demand jump", () => {
  it("tracks calendar cache, total pages, and day jump cancellation state in sakamichiEngine", () => {
    expect(sakamichiEngineSource).toContain("msgCalendarCache: {}");
    expect(sakamichiEngineSource).toContain("msgTotalPages: 1");
    expect(sakamichiEngineSource).toContain("dayJumpVer: 0");
    expect(sakamichiEngineSource).toContain("function getMsgCalendarCacheKey()");
    expect(sakamichiEngineSource).toContain("function invalidateFavCalendarCache(member)");
    expect(sakamichiEngineSource).toContain("async function fetchMsgCalendarDays(signal)");
    expect(sakamichiEngineSource).toContain("function buildMonthRailDays(loadedAnchors)");
    expect(sakamichiEngineSource).toContain("async function jumpToTimelineDay(targetKey, btnEl)");
  });

  it("loads calendar days in parallel on reset and builds rail days from full month index", () => {
    expect(sakamichiEngineSource).toMatch(
      /Promise\.all\(\[api\(url,\s*signal\s*\?\s*\{\s*signal\s*\}\s*:\s*undefined\),\s*fetchMsgCalendarDays\(signal\)\]\)/
    );
    expect(sakamichiEngineSource).toContain("const railDays = buildMonthRailDays(msgDateAnchors);");
    expect(sakamichiEngineSource).toContain("void jumpToTimelineDay(key, btn);");
    expect(sakamichiEngineSource).toContain("invalidateFavCalendarCache(state.selectedMember);");
  });

  it("defines subtle loading indicator styles for in-flight timeline day jumps", () => {
    expect(sakamichiCssSource).toContain('html[data-skin="sakamichi"] .tl-day.is-loading');
    expect(sakamichiCssSource).toContain('html[data-skin="sakamichi"] .tl-day.is-loading::before');
    expect(sakamichiCssSource).toContain("@keyframes tlDayPulse");
  });
});
