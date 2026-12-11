import { describe, expect, it } from "vitest";
import { mount } from "@vue/test-utils";
import AdminRevisionPill from "@/components/shared/AdminRevisionPill.vue";

const FULL_REV = "7a9792269cfc741a9e79ff2e520faef25c74638d6427428eae618d13417d9b63";

describe("AdminRevisionPill", () => {
  it("renders a static span pill with abbreviated hash and full hash in title", () => {
    const wrapper = mount(AdminRevisionPill, {
      props: { revision: FULL_REV, variant: "sakamichi" },
    });

    const pill = wrapper.get('[data-testid="admin-rev-pill"]');
    expect(pill.element.tagName).toBe("SPAN");
    expect(pill.text()).toBe("rev: 7a979226");
    expect(pill.attributes("title")).toContain(FULL_REV);
  });

  it("does not expand or spawn a popover on click", async () => {
    const wrapper = mount(AdminRevisionPill, {
      props: { revision: FULL_REV, variant: "editorial" },
      attachTo: document.body,
    });

    const pill = wrapper.get('[data-testid="admin-rev-pill"]');
    await pill.trigger("click");

    expect(pill.text()).toBe("rev: 7a979226");
    expect(document.body.querySelector('[data-testid="admin-rev-popover"]')).toBeNull();
    wrapper.unmount();
  });

  it("hides when empty by default, or shows readonly when showEmpty is true", () => {
    const hiddenWrapper = mount(AdminRevisionPill, {
      props: { revision: "", variant: "sakamichi" },
    });
    expect(hiddenWrapper.find('[data-testid="admin-rev-pill"]').exists()).toBe(false);

    const readonlyWrapper = mount(AdminRevisionPill, {
      props: { revision: "", variant: "editorial", showEmpty: true },
    });
    const pill = readonlyWrapper.get('[data-testid="admin-rev-pill"]');
    expect(pill.text()).toBe("rev: readonly");
    expect(pill.attributes("title")).toBeUndefined();
  });
});
