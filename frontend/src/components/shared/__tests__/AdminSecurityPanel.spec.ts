import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import AdminSecurityPanel from "@/components/shared/AdminSecurityPanel.vue";
import { useAdminStore } from "@/core/stores/admin";

function jsonResponse(payload: unknown, status = 200): Response {
  return new Response(JSON.stringify(payload), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("AdminSecurityPanel", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.restoreAllMocks();
    window.localStorage.clear();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  function installFetchMock() {
    const state = {
      rules: [
        {
          id: 1,
          cidr_or_ip: "203.0.113.0/24",
          action: "allow",
          note: "office",
          created_by: "admin",
          created_at: 1700000000,
          expires_at: null,
        },
      ],
      bans: [
        {
          ip: "198.51.100.77",
          reason: "probe_404",
          hit_count: 6,
          banned_at: Math.floor(Date.now() / 1000) - 60,
          expires_at: Math.floor(Date.now() / 1000) + 1740,
          last_path: "/.env",
          sample_ua: "curl/8.5",
        },
      ],
      diagCalls: 0,
      secretCalls: [] as Array<Record<string, unknown>>,
      postRuleBodies: [] as Array<Record<string, unknown>>,
      overviewUrls: [] as string[],
      visitorsUrls: [] as string[],
    };

    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      const method = (init?.method || "GET").toUpperCase();

      if (url.startsWith("/api/security/overview")) {
        state.overviewUrls.push(url);
        const is24h = url.includes("days=1");
        return jsonResponse({
          ok: true,
          days: is24h ? 1 : 7,
          filters: { scope: "exclude_admin", exclude_private: true },
          data_source: "events",
          session_context: { resolved_ip: "203.0.113.50", peer_ip: "172.20.0.1" },
          summary: {
            pv: is24h ? 210 : 1280,
            uv: is24h ? 45 : 342,
            blocked_count: 47,
            rate_limited_count: 12,
            error_4xx: 58,
            error_5xx: 2,
            bytes_sent: 2048000,
            active_bans: state.bans.length,
            active_rules: state.rules.length,
            unique_regions: 8,
          },
          trend: {
            daily: [
              { date_key: "2026-12-07", pv: 400, uv: 100, blocked_count: 10, rate_limited_count: 2, error_4xx: 12, error_5xx: 0, bytes_sent: 500000, avg_latency_ms: 14 },
              { date_key: "2026-12-08", pv: 520, uv: 130, blocked_count: 19, rate_limited_count: 5, error_4xx: 20, error_5xx: 1, bytes_sent: 700000, avg_latency_ms: 16 },
              { date_key: "2026-12-09", pv: 360, uv: 112, blocked_count: 18, rate_limited_count: 5, error_4xx: 26, error_5xx: 1, bytes_sent: 848000, avg_latency_ms: 15 },
            ],
            hourly: [
              { hour_key: "2026-12-09 08:00", pv: 90, unique_ips: 20, blocked_count: 3, error_4xx: 4, error_5xx: 0, avg_latency_ms: 11 },
              { hour_key: "2026-12-09 09:00", pv: 120, unique_ips: 25, blocked_count: 6, error_4xx: 7, error_5xx: 0, avg_latency_ms: 13 },
            ],
          },
          modules: [
            { module: "blogs", hits: 640, unique_ips: 190 },
            { module: "messages", hits: 410, unique_ips: 150 },
          ],
          top_members: [
            { member_name: "遠藤さくら", hits: 320, unique_ips: 95 },
          ],
          geo_top: [],
          active_users: [
            { actor: "admin", role: "admin", hits: 88, last_seen: 1700000100 },
          ],
          top_ips: [
            { ip: "203.0.113.50", geo_label: "日本 · 东京", hits: 240, blocked_hits: 0, last_seen: 1700000100 },
          ],
          top_blocked_ips: [
            { ip: "198.51.100.77", geo_label: "", hits: 19, last_reason: "probe_404", last_seen: 1700000100 },
          ],
        });
      }

      if (url.startsWith("/api/security/visitors")) {
        state.visitorsUrls.push(url);
        return jsonResponse({
          ok: true,
          total: 120,
          page: url.includes("page=2") ? 2 : 1,
          limit: url.includes("limit=50") ? 50 : 20,
          session_context: { resolved_ip: "203.0.113.50", peer_ip: "172.20.0.1" },
          items: [
            {
              id: 101,
              ts: 1700000100,
              ip: "203.0.113.50",
              geo_label: "日本 · 东京",
              actor: "admin",
              role: "admin",
              method: "GET",
              path_group: "/api/archive/blogs",
              raw_path: "/api/archive/blogs?member=遠藤さくら",
              module: "blogs",
              member_name: "遠藤さくら",
              status: 200,
              latency_ms: 12.4,
              bytes_sent: 4096,
              ua_family: "Chrome",
              device_type: "desktop",
              request_id: "req-1",
              blocked_reason: "",
            },
            {
              id: 102,
              ts: 1700000090,
              ip: "198.51.100.77",
              geo_label: "",
              actor: "",
              role: "",
              method: "GET",
              path_group: "/.env",
              raw_path: "/.env",
              module: "other",
              member_name: "",
              status: 403,
              latency_ms: 1.5,
              bytes_sent: 64,
              ua_family: "curl",
              device_type: "bot",
              request_id: "req-2",
              blocked_reason: "auto_ban",
            },
            {
              id: 103,
              ts: 1700000080,
              ip: "10.0.0.5",
              geo_label: "内网 / 局域网",
              actor: "",
              role: "",
              method: "GET",
              path_group: "/archive",
              raw_path: "/archive",
              module: "home",
              member_name: "",
              status: 200,
              latency_ms: 3.1,
              bytes_sent: 512,
              ua_family: "Chrome",
              device_type: "desktop",
              request_id: "req-3",
              blocked_reason: "",
            },
            {
              id: 104,
              ts: 1700000070,
              ip: "172.20.0.1",
              geo_label: "内网 / 局域网",
              actor: "",
              role: "",
              method: "GET",
              path_group: "/archive",
              raw_path: "/archive",
              module: "home",
              member_name: "",
              status: 200,
              latency_ms: 2.0,
              bytes_sent: 256,
              ua_family: "Chrome",
              device_type: "desktop",
              request_id: "req-4",
              blocked_reason: "",
            },
          ],
        });
      }

      if (url === "/api/security/rules" && method === "GET") {
        return jsonResponse({ ok: true, rules: state.rules });
      }

      if (url === "/api/security/rules" && method === "POST") {
        const body = JSON.parse(String(init?.body || "{}"));
        state.postRuleBodies.push(body);
        if (body.cidr_or_ip === "127.0.0.1") {
          return jsonResponse({ ok: false, errors: ["禁止封禁回环地址段（127.0.0.0/8）"] }, 400);
        }
        const created = {
          id: 99,
          cidr_or_ip: body.cidr_or_ip,
          action: body.action,
          note: body.note || "",
          created_by: "admin",
          created_at: 1700000200,
          expires_at: body.expires_seconds ? 1700000200 + body.expires_seconds : null,
        };
        state.rules.unshift(created);
        return jsonResponse({ ok: true, rule: created });
      }

      if (url.startsWith("/api/security/rules/") && method === "DELETE") {
        const id = Number(url.split("/").pop());
        state.rules = state.rules.filter((r) => r.id !== id);
        return jsonResponse({ ok: true, deleted: true, rule_id: id });
      }

      if (url === "/api/security/bans" && method === "GET") {
        return jsonResponse({ ok: true, bans: state.bans });
      }

      if (url.startsWith("/api/security/bans/") && method === "DELETE") {
        const ip = decodeURIComponent(url.split("/").pop() || "");
        state.bans = state.bans.filter((b) => b.ip !== ip);
        return jsonResponse({ ok: true, released: true, ip });
      }

      if (url === "/api/security/ip-diagnostic" && method === "GET") {
        state.diagCalls += 1;
        return jsonResponse({
          ok: true,
          peer_ip: "172.18.0.1",
          peer_trusted: true,
          secret_configured: true,
          secret_matched: state.diagCalls > 1,
          raw_headers: {
            "X-Forwarded-For": "203.0.113.50",
            "X-Real-IP": "203.0.113.50",
          },
          resolved_ip: "203.0.113.50",
          resolution_source: "x_forwarded_for",
          geo_label: "",
          warnings: state.diagCalls > 1 ? [] : ["proxy_secret_header 未匹配"],
        });
      }

      if (url === "/api/secrets" && method === "POST") {
        const body = JSON.parse(String(init?.body || "{}"));
        state.secretCalls.push(body);
        return jsonResponse({ ok: true, saved: true, revision: "rev-secret-2", updated: ["WEBUI_PROXY_SECRET"] });
      }

      if (url === "/api/users" && method === "GET") {
        return jsonResponse({
          ok: true,
          users: [
            { username: "sakura_admin", role: "admin", is_me: true },
            { username: "viewer_one", role: "viewer", is_me: false },
          ],
        });
      }

      return jsonResponse({ ok: true });
    });

    return { state, fetchSpy };
  }

  it("renders KPI cards, inline SVG trend chart, and switches time range in overview sub-tab", async () => {
    const { fetchSpy } = installFetchMock();
    const wrapper = mount(AdminSecurityPanel);
    await flushPromises();

    const text = wrapper.text();
    expect(text).toContain("1,280");
    expect(text).toContain("342");
    expect(text).toContain("47");
    expect(text).toContain("1"); // active_bans
    expect(text).toContain("遠藤さくら");
    expect(text).toContain("203.0.113.50");
    expect(text).toContain("198.51.100.77");

    // Inline SVG dual-line trend chart must render with polylines
    const svg = wrapper.find("svg[data-testid='security-trend-svg']");
    expect(svg.exists()).toBe(true);
    expect(svg.findAll("polyline").length).toBeGreaterThanOrEqual(2);

    // Switch time range to 24h (days=1)
    const btn24h = wrapper.findAll("button").find((b) => b.text().includes("24h"));
    expect(btn24h).toBeTruthy();
    await btn24h!.trigger("click");
    await flushPromises();

    expect(fetchSpy).toHaveBeenCalledWith(expect.stringContaining("/api/security/overview?days=1"), expect.anything());
    expect(wrapper.text()).toContain("210");
  });

  it("switches across all 4 sub-tabs, handles rules/bans CRUD, IP diagnostic refresh, and config binding", async () => {
    const { state, fetchSpy } = installFetchMock();
    const adminStore = useAdminStore();
    adminStore.config = { security: { enabled: true, ip_resolution: { header_mode: "auto", trusted_hops: 1 } } };
    adminStore.revision = "rev-1";
    // Initialize snapshot cleanly by calling internal pattern via loadOverview or patch
    // Wait: let's also test store.config.security mutation directly
    const wrapper = mount(AdminSecurityPanel);
    await flushPromises();

    // 1. Switch to visitors sub-tab
    await wrapper.find("button[data-subtab='visitors']").trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("/api/archive/blogs?member=遠藤さくら");
    expect(wrapper.text()).toContain("auto_ban");

    // 2. Switch to rules sub-tab -> release ban + add rule + backend 400 display
    await wrapper.find("button[data-subtab='rules']").trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("198.51.100.77");
    expect(wrapper.text()).toContain("203.0.113.0/24");

    // Release auto-ban
    const releaseBtn = wrapper.find("button[data-release-ban='198.51.100.77']");
    expect(releaseBtn.exists()).toBe(true);
    await releaseBtn.trigger("click");
    await flushPromises();
    expect(state.bans).toHaveLength(0);
    expect(wrapper.text()).toContain("已解封");

    // Try submitting invalid/self-lockout rule -> displays 400 error from backend
    await wrapper.find("input[data-test='rule-cidr-input']").setValue("127.0.0.1");
    await wrapper.find("select[data-test='rule-action-select']").setValue("block");
    await wrapper.find("button[data-test='rule-submit-btn']").trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("禁止封禁回环地址段");

    // Submit valid block rule
    await wrapper.find("input[data-test='rule-cidr-input']").setValue("198.51.100.88");
    await wrapper.find("input[data-test='rule-note-input']").setValue("bad scanner");
    await wrapper.find("button[data-test='rule-submit-btn']").trigger("click");
    await flushPromises();
    expect(state.rules.some((r) => r.cidr_or_ip === "198.51.100.88" && r.action === "block")).toBe(true);

    // Delete the created rule
    const delBtn = wrapper.find("button[data-delete-rule='99']");
    expect(delBtn.exists()).toBe(true);
    await delBtn.trigger("click");
    await flushPromises();
    expect(state.rules.some((r) => r.id === 99)).toBe(false);

    // 3. Switch to diagnostic sub-tab
    await wrapper.find("button[data-subtab='diagnostic']").trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("172.18.0.1");
    expect(wrapper.text()).toContain("203.0.113.50");
    expect(wrapper.text()).toContain("proxy_secret_header 未匹配");

    // Refresh diagnostic
    await wrapper.find("button[data-test='refresh-diag-btn']").trigger("click");
    await flushPromises();
    expect(state.diagCalls).toBe(2);
    expect(wrapper.text()).toContain("已匹配");

    // Write-only WEBUI_PROXY_SECRET submission
    const secretInput = wrapper.find("input[data-test='proxy-secret-input']");
    await secretInput.setValue("super-secret-value-123");
    await wrapper.find("button[data-test='proxy-secret-submit']").trigger("click");
    await flushPromises();
    expect(state.secretCalls).toHaveLength(1);
    expect(state.secretCalls[0]).toMatchObject({
      values: { WEBUI_PROXY_SECRET: "super-secret-value-123" },
    });
    expect((secretInput.element as HTMLInputElement).value).toBe("");
    expect(wrapper.html()).not.toContain("super-secret-value-123");

    // Policy binding updates store.config.security
    const headerModeSelect = wrapper.find("select[data-test='sec-header-mode']");
    await headerModeSelect.setValue("x_real_ip");
    expect((adminStore.config?.security as Record<string, Record<string, unknown>>).ip_resolution.header_mode).toBe("x_real_ip");

    // Multiline trusted_proxies editing must preserve newlines/trailing delimiter and update store
    const proxiesTextarea = wrapper.find("textarea[data-test='sec-trusted-proxies']");
    expect(proxiesTextarea.exists()).toBe(true);
    await proxiesTextarea.setValue("127.0.0.0/8\n10.0.0.0/8\n");
    await flushPromises();
    expect((proxiesTextarea.element as HTMLTextAreaElement).value).toBe("127.0.0.0/8\n10.0.0.0/8\n");
    expect((adminStore.config?.security as Record<string, Record<string, unknown>>).ip_resolution.trusted_proxies).toEqual([
      "127.0.0.0/8",
      "10.0.0.0/8",
    ]);

    // Switch back to overview
    await wrapper.find("button[data-subtab='overview']").trigger("click");
    await flushPromises();
    expect(fetchSpy).toHaveBeenCalled();

    // 4. Switch to users sub-tab -> renders AdminUsersPanel (access switch, session hours, users list)
    await wrapper.find("button[data-subtab='users']").trigger("click");
    await flushPromises();
    expect(wrapper.find("[data-testid='security-users-view']").exists()).toBe(true);
    expect(wrapper.text()).toContain("访问与会话策略");
    expect(wrapper.text()).toContain("sakura_admin");
    expect(wrapper.text()).toContain("viewer_one");
  });

  it("rejects malformed multi-slash or out-of-range CIDR inputs client-side, uses ip2region wording, and uses unique SVG keys across midnight", async () => {
    const warnSpy = vi.spyOn(console, "warn").mockImplementation(() => {});
    const { fetchSpy } = installFetchMock();
    // Override overview mock once with 24h cross-midnight duplicate HH:00 labels
    fetchSpy.mockImplementationOnce(async () =>
      jsonResponse({
        ok: true,
        days: 1,
        summary: {
          pv: 100,
          uv: 10,
          blocked_count: 2,
          rate_limited_count: 0,
          error_4xx: 3,
          error_5xx: 0,
          bytes_sent: 1024,
          active_bans: 1,
          active_rules: 1,
          unique_regions: 0,
        },
        trend: {
          daily: [],
          hourly: [
            { hour_key: "2026-12-08 08:00", pv: 10, unique_ips: 2, blocked_count: 0, error_4xx: 0, error_5xx: 0, avg_latency_ms: 10 },
            { hour_key: "2026-12-08 20:00", pv: 20, unique_ips: 3, blocked_count: 1, error_4xx: 1, error_5xx: 0, avg_latency_ms: 11 },
            { hour_key: "2026-12-09 08:00", pv: 30, unique_ips: 5, blocked_count: 1, error_4xx: 2, error_5xx: 0, avg_latency_ms: 12 },
          ],
        },
        modules: [],
        top_members: [],
        geo_top: [],
        active_users: [],
        top_ips: [],
        top_blocked_ips: [],
      }),
    );

    const wrapper = mount(AdminSecurityPanel);
    await flushPromises();

    // 1. Geo wording updated from GeoLite2 to ip2region
    expect(wrapper.text()).toContain("可选挂载离线 ip2region 库后自动解析");
    expect(wrapper.text()).not.toContain("GeoLite2");

    // 2. Switch to 24h view -> cross-midnight duplicate "08:00" labels must not emit duplicate-key warnings
    await wrapper.find("button[data-subtab='overview']").trigger("click");
    const svg = wrapper.find("svg[data-testid='security-trend-svg']");
    expect(svg.exists()).toBe(true);
    const dupKeyWarn = warnSpy.mock.calls.some((args) =>
      args.some((a) => String(a).includes("Duplicate keys detected")),
    );
    expect(dupKeyWarn).toBe(false);

    // 3. Rules validation: reject multi-slash and out-of-range CIDR prefixes client-side
    await wrapper.find("button[data-subtab='rules']").trigger("click");
    await flushPromises();

    const postRuleCountBefore = fetchSpy.mock.calls.filter(
      ([u, init]) => String(u) === "/api/security/rules" && (init?.method || "GET") === "POST",
    ).length;

    for (const invalidCidr of ["198.51.100.1/24/32", "198.51.100.1/999", "2001:db8::/129"]) {
      await wrapper.find("input[data-test='rule-cidr-input']").setValue(invalidCidr);
      await wrapper.find("button[data-test='rule-submit-btn']").trigger("click");
      await flushPromises();
      expect(wrapper.text()).toContain("请输入合法的 IPv4 / IPv6 地址或 CIDR 网段");
    }

    const postRuleCountAfter = fetchSpy.mock.calls.filter(
      ([u, init]) => String(u) === "/api/security/rules" && (init?.method || "GET") === "POST",
    ).length;
    expect(postRuleCountAfter).toBe(postRuleCountBefore);
  });

  it("configures lightweight WAF mode and GeoIP country blocking presets/input into store.config.security", async () => {
    installFetchMock();
    const adminStore = useAdminStore();
    adminStore.config = {
      security: {
        enabled: true,
        waf: { enabled: true, mode: "block", auto_ban_on_hit: true, ban_threshold: 1, ban_seconds: 1800, block_scanner_ua: true },
        geo_block: { enabled: false, blocked_countries: [], exempt_authenticated: true },
      },
    };
    adminStore.revision = "rev-waf-1";

    const wrapper = mount(AdminSecurityPanel);
    await flushPromises();

    await wrapper.find("button[data-subtab='diagnostic']").trigger("click");
    await flushPromises();

    expect(wrapper.find("[data-testid='security-waf-policy']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='security-geoblock-policy']").exists()).toBe(true);

    // Switch WAF mode to observe
    await wrapper.find("select[data-test='sec-waf-mode']").setValue("observe");
    expect((adminStore.config?.security as Record<string, Record<string, unknown>>).waf.mode).toBe("observe");

    // Enable GeoIP blocking and toggle JP preset + enter TR
    await wrapper.find("input[data-test='sec-geoblock-enabled']").setValue(true);
    await wrapper.find("button[data-geo-country='JP']").trigger("click");
    expect((adminStore.config?.security as Record<string, Record<string, unknown>>).geo_block.enabled).toBe(true);
    expect((adminStore.config?.security as Record<string, Record<string, unknown>>).geo_block.blocked_countries).toEqual(["JP"]);

    const geoInput = wrapper.find("input[data-test='sec-geo-countries']");
    await geoInput.setValue("jp, tr");
    expect((adminStore.config?.security as Record<string, Record<string, unknown>>).geo_block.blocked_countries).toEqual(["JP", "TR"]);
  });

  it("supports noise filtering, dual-axis tooltip, top-8 expand, drill-down, safe confirm modal, and visitors pagination enhancements", async () => {
    const { state } = installFetchMock();
    const wrapper = mount(AdminSecurityPanel);
    await flushPromises();

    // Default overview loads with exclude_admin & exclude_private=true
    expect(state.overviewUrls[0]).toContain("scope=exclude_admin");
    expect(state.overviewUrls[0]).toContain("exclude_private=true");

    // Dual Y-axis SVG labels and hover tooltip
    const svg = wrapper.find("svg[data-testid='security-trend-svg']");
    expect(svg.text()).toContain("PV");
    expect(svg.text()).toContain("拦截");
    await svg.find("[data-chart-point='2026-12-08']").trigger("mouseenter");
    await flushPromises();
    const tooltip = wrapper.find("[data-testid='security-trend-tooltip']");
    expect(tooltip.exists()).toBe(true);
    expect(tooltip.text()).toContain("2026-12-08");
    expect(tooltip.text()).toContain("520");

    // Switch scope to archive_only and toggle exclude_private off
    await wrapper.find("button[data-scope='archive_only']").trigger("click");
    await flushPromises();
    expect(state.overviewUrls.at(-1)).toContain("scope=archive_only");

    await wrapper.find("button[data-test='toggle-exclude-private']").trigger("click");
    await flushPromises();
    expect(state.overviewUrls.at(-1)).toContain("exclude_private=false");

    // Inline badges on overview top IPs (203.0.113.50 is current session & allowlisted; 198.51.100.77 is auto-banned)
    expect(wrapper.text()).toContain("当前会话");
    expect(wrapper.text()).toContain("已加白");
    expect(wrapper.text()).toContain("自动封禁中");

    // Drill-down from overview IP -> Visitors with pre-filled IP filter
    await wrapper.find("button[data-drill-ip='203.0.113.50']").trigger("click");
    await flushPromises();
    expect(wrapper.find("[data-testid='security-visitors-view']").exists()).toBe(true);
    expect((wrapper.find("input[data-test='visitors-filter-ip']").element as HTMLInputElement).value).toBe("203.0.113.50");
    expect(state.visitorsUrls.at(-1)).toContain("ip=203.0.113.50");

    // Current session IP & peer gateway IP block buttons must be disabled
    expect(wrapper.find("button[data-quick-block='203.0.113.50']").attributes("disabled")).toBeDefined();
    expect(wrapper.find("button[data-quick-block='172.20.0.1']").attributes("disabled")).toBeDefined();
    expect(wrapper.text()).toContain("反代/网关");

    // Quick block on public offending IP opens confirm modal (no immediate POST!)
    const postCountBefore = state.postRuleBodies.length;
    await wrapper.find("button[data-quick-block='198.51.100.77']").trigger("click");
    await flushPromises();
    expect(state.postRuleBodies.length).toBe(postCountBefore);
    const modal = document.body.querySelector("[data-testid='quick-rule-confirm-modal']");
    expect(modal).not.toBeNull();

    // Choose 30 minutes (1800s) and confirm
    (modal!.querySelector("button[data-duration='1800']") as HTMLButtonElement).click();
    await flushPromises();
    (modal!.querySelector("button[data-test='quick-rule-confirm-submit']") as HTMLButtonElement).click();
    await flushPromises();
    expect(state.postRuleBodies.length).toBe(postCountBefore + 1);
    expect(state.postRuleBodies.at(-1)).toMatchObject({
      cidr_or_ip: "198.51.100.77",
      action: "block",
      expires_seconds: 1800,
    });

    // Private LAN IP requires mandatory warning checkbox
    await wrapper.find("button[data-quick-block='10.0.0.5']").trigger("click");
    await flushPromises();
    const privModal = document.body.querySelector("[data-testid='quick-rule-confirm-modal']");
    expect(privModal).not.toBeNull();
    const submitBtn = privModal!.querySelector("button[data-test='quick-rule-confirm-submit']") as HTMLButtonElement;
    expect(submitBtn.hasAttribute("disabled")).toBe(true);
    const confirmCheckbox = privModal!.querySelector("input[data-test='confirm-private-block']") as HTMLInputElement;
    confirmCheckbox.checked = true;
    confirmCheckbox.dispatchEvent(new Event("change"));
    await flushPromises();
    expect(submitBtn.hasAttribute("disabled")).toBe(false);
    submitBtn.click();
    await flushPromises();
    expect(state.postRuleBodies.at(-1)).toMatchObject({
      cidr_or_ip: "10.0.0.5",
      confirm_private: true,
    });

    // Visitors time range, limit select, page jump & refresh
    await wrapper.find("button[data-visitor-days='30']").trigger("click");
    await flushPromises();
    expect(state.visitorsUrls.at(-1)).toContain("days=30");

    await wrapper.find("select[data-test='visitors-limit-select']").setValue("50");
    await flushPromises();
    expect(state.visitorsUrls.at(-1)).toContain("limit=50");

    await wrapper.find("input[data-test='visitors-jump-input']").setValue("2");
    await wrapper.find("button[data-test='visitors-jump-btn']").trigger("click");
    await flushPromises();
    expect(state.visitorsUrls.at(-1)).toContain("page=2");

    const vCountBefore = state.visitorsUrls.length;
    await wrapper.find("button[data-test='visitors-refresh-btn']").trigger("click");
    await flushPromises();
    expect(state.visitorsUrls.length).toBe(vCountBefore + 1);

    // Switching back to overview always reloads overview to stay synced
    const ovCountBefore = state.overviewUrls.length;
    await wrapper.find("button[data-subtab='overview']").trigger("click");
    await flushPromises();
    expect(state.overviewUrls.length).toBe(ovCountBefore + 1);
  });
});
