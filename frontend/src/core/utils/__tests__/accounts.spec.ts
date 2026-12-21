import { describe, expect, it } from "vitest";
import {
  ACCOUNT_ID_REGEX,
  generateUniqueAccountId,
  isValidAccountId,
  resolveAccountDisplayName,
  validateAccountDisplayName,
} from "@/core/utils/accounts";

describe("account utilities", () => {
  it("generates unique immutable account IDs per group prefix", () => {
    const nogiId = generateUniqueAccountId("nogizaka46", []);
    const sakuraId = generateUniqueAccountId("sakurazaka46", [nogiId]);
    const hinataId = generateUniqueAccountId("hinatazaka46", [nogiId, sakuraId]);
    const yodelId = generateUniqueAccountId("yodel", [nogiId, sakuraId, hinataId]);

    expect(nogiId).toMatch(/^nogi_[a-z0-9]{6}$/);
    expect(sakuraId).toMatch(/^sakura_[a-z0-9]{6}$/);
    expect(hinataId).toMatch(/^hinata_[a-z0-9]{6}$/);
    expect(yodelId).toMatch(/^yodel_[a-z0-9]{6}$/);
    expect(ACCOUNT_ID_REGEX.test(nogiId)).toBe(true);
    expect(isValidAccountId(nogiId)).toBe(true);
  });

  it("validates display names allowing Chinese/spaces and rejecting invalid inputs", () => {
    expect(validateAccountDisplayName("乃木坂主号 · 冨里奈央")).toBeNull();
    expect(validateAccountDisplayName("   ")).toBe("请输入账号名称");
    expect(validateAccountDisplayName("line1\nline2")).toBe("账号名称不能包含换行");
    expect(validateAccountDisplayName("a".repeat(65))).toBe("账号名称最多 64 个字符");
  });

  it("resolves display name with fallback to account ID", () => {
    const accounts = {
      nogi_k8x2m9: { name: "乃木坂主号", group: "nogizaka46" },
      legacy_acc: { group: "sakurazaka46" },
      blank_acc: { name: "   ", group: "hinatazaka46" },
    };
    expect(resolveAccountDisplayName(accounts, "nogi_k8x2m9")).toBe("乃木坂主号");
    expect(resolveAccountDisplayName(accounts, "legacy_acc")).toBe("legacy_acc");
    expect(resolveAccountDisplayName(accounts, "blank_acc")).toBe("blank_acc");
    expect(resolveAccountDisplayName(accounts, "missing_acc")).toBe("missing_acc");
    expect(resolveAccountDisplayName(null, "nogi_k8x2m9")).toBe("nogi_k8x2m9");
  });

  it("validates custom account IDs strictly", () => {
    expect(isValidAccountId("nogi_main_1")).toBe(true);
    expect(isValidAccountId("Nogi_Main")).toBe(false);
    expect(isValidAccountId("中文账号")).toBe(false);
    expect(isValidAccountId("")).toBe(false);
  });
});
