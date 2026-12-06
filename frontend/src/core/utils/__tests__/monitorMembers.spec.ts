import { describe, expect, it } from "vitest";
import {
  buildMonitorMemberEntry,
  isMonitorMemberPresent,
  resolveMonitorMemberLabel,
} from "@/core/utils/monitorMembers";

describe("monitorMembers utilities", () => {
  it("allows members with the same numeric ID across nogizaka46, sakurazaka46, hinatazaka46, and yodel", () => {
    const monitor = [
      { id: "1", name: "乃木坂成员", account: "nogi_acc" },
      { id: "1", name: "樱坂成员", account: "sakura_acc" },
      { id: "1", name: "日向坂成员", account: "hinata_acc" },
    ];

    expect(isMonitorMemberPresent(monitor, { id: "1", name: "Yodel成员", account: "yodel_acc" })).toBe(false);
    expect(isMonitorMemberPresent(monitor, { id: 1, name: "Yodel成员", account: "yodel_acc" })).toBe(false);
    expect(isMonitorMemberPresent(monitor, { id: "1", name: "乃木坂成员", account: "nogi_acc" })).toBe(true);
    expect(isMonitorMemberPresent(monitor, { id: 1, name: "樱坂成员", account: "sakura_acc" })).toBe(true);
  });

  it("allows monitoring the same member name under different accounts or groups", () => {
    const monitor = [{ id: "10", name: "冨里奈央", account: "nogi_acc" }];

    expect(isMonitorMemberPresent(monitor, { id: "10", name: "冨里奈央", account: "yodel_acc" })).toBe(false);
    expect(isMonitorMemberPresent(monitor, { name: "冨里奈央", account: "nogi_acc" })).toBe(true);
    expect(isMonitorMemberPresent(monitor, { name: "冨里奈央", account: "yodel_acc" })).toBe(false);
  });

  it("handles accountless fallback entries without blocking scoped accounts", () => {
    const monitor = ["遠藤さくら", { id: "5", name: "田村保乃" }];

    expect(isMonitorMemberPresent(monitor, { id: "5", name: "遠藤さくら", account: "nogi_acc" })).toBe(false);
    expect(isMonitorMemberPresent(monitor, { name: "遠藤さくら" })).toBe(true);
    expect(isMonitorMemberPresent(monitor, { id: "5", name: "田村保乃" })).toBe(true);
    expect(isMonitorMemberPresent(monitor, { id: "6", name: "田村保乃" })).toBe(false);
  });

  it("buildMonitorMemberEntry prioritizes candidate.account and stringifies numeric IDs", () => {
    expect(
      buildMonitorMemberEntry(
        { id: 42, name: "  Yodel成员B ", account: "yodel_acc", group: "yodel" },
        "nogi_acc",
      ),
    ).toEqual({
      name: "Yodel成员B",
      id: "42",
      account: "yodel_acc",
    });

    expect(buildMonitorMemberEntry({ name: "Fallback成员" }, "hinata_acc")).toEqual({
      name: "Fallback成员",
      account: "hinata_acc",
    });
  });

  it("resolveMonitorMemberLabel distinguishes same member_id across groups via account group lookup", () => {
    const config = {
      accounts: {
        nogi_acc: { group: "nogizaka46", auth: "web" },
        yodel_acc: { group: "yodel", auth: "web" },
      },
      monitor: [
        { id: "1", name: "乃木坂1号", account: "nogi_acc" },
        { id: "1", name: "Yodel1号", account: "yodel_acc" },
      ],
    };

    expect(resolveMonitorMemberLabel(config, "1", "nogizaka46")).toBe("乃木坂1号");
    expect(resolveMonitorMemberLabel(config, "1", "yodel")).toBe("Yodel1号");
    expect(resolveMonitorMemberLabel(config, "99", "yodel", "备用名称")).toBe("备用名称");
    expect(resolveMonitorMemberLabel(config, undefined, "yodel")).toBe("未知成员");
  });
});
