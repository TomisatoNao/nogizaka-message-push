export type MonitorEntry = Record<string, unknown> | string;

export interface MonitorCandidate {
  id?: number | string | null;
  name: string;
  account?: string;
  group?: string;
}

export function normalizeMemberName(value: unknown): string {
  return String(value ?? "").replace(/\s+/g, "").trim();
}

export function normalizeMemberId(value: unknown): string {
  return value === undefined || value === null ? "" : String(value).trim();
}

export function normalizeAccountId(value: unknown): string {
  return String(value ?? "").trim();
}

/**
 * Determine whether a candidate member is already monitored.
 * When `candidate.account` is present, matching is strictly scoped to that account
 * so identical numeric IDs or names across different groups/accounts never collide.
 */
export function isMonitorMemberPresent(
  monitorList: readonly MonitorEntry[],
  candidate: MonitorCandidate,
): boolean {
  const candAcc = normalizeAccountId(candidate.account);
  const candId = normalizeMemberId(candidate.id);
  const candName = normalizeMemberName(candidate.name);

  return monitorList.some((item) => {
    if (typeof item === "string") {
      return !candAcc && Boolean(candName) && normalizeMemberName(item) === candName;
    }
    if (!item || typeof item !== "object") return false;

    const itemAcc = normalizeAccountId(item.account ?? item.account_id);
    const itemId = normalizeMemberId(item.id ?? item.member_id ?? item.m_id);
    const itemName = normalizeMemberName(item.name ?? item.member ?? item.m_name);

    if (candAcc) {
      if (itemAcc !== candAcc) return false;
      if (candId && itemId) return itemId === candId;
      return Boolean(candName && itemName === candName);
    }

    if (!candName || itemName !== candName) return false;
    if (candId && itemId) return itemId === candId;
    return true;
  });
}

/**
 * Build a config.monitor entry normalized to schema types (string id, resolved account).
 */
export function buildMonitorMemberEntry(
  candidate: MonitorCandidate,
  fallbackAccount?: string,
): Record<string, unknown> {
  const acc = normalizeAccountId(candidate.account) || normalizeAccountId(fallbackAccount);
  const id = normalizeMemberId(candidate.id);
  const entry: Record<string, unknown> = {
    name: String(candidate.name || "").trim(),
  };
  if (id) entry.id = id;
  if (acc) entry.account = acc;
  return entry;
}

/**
 * Resolve display label for a diagnostic/recovery item scoped by member_id and group_type.
 */
export function resolveMonitorMemberLabel(
  config: Record<string, unknown> | null | undefined,
  memberId: unknown,
  groupType?: unknown,
  fallbackName?: unknown,
): string {
  const mid = normalizeMemberId(memberId);
  const gtype = String(groupType ?? "").trim().toLowerCase();
  const rawAccounts = config?.accounts;
  const accounts =
    rawAccounts && typeof rawAccounts === "object"
      ? (rawAccounts as Record<string, Record<string, unknown>>)
      : {};

  if (mid && Array.isArray(config?.monitor)) {
    const hit = (config.monitor as MonitorEntry[]).find((entry) => {
      if (!entry || typeof entry !== "object") return false;
      const entryId = normalizeMemberId(entry.m_id ?? entry.member_id ?? entry.id);
      if (entryId !== mid) return false;
      const accId = normalizeAccountId(entry.account ?? entry.account_id);
      const acc = accId ? accounts[accId] : undefined;
      const entryGroup = String(entry.group_type || acc?.group || acc?.group_type || "")
        .trim()
        .toLowerCase();
      if (entryGroup && gtype && entryGroup !== gtype) return false;
      return true;
    }) as Record<string, unknown> | undefined;

    if (hit) {
      return String(hit.m_name || hit.name || hit.member || `成员 ${mid}`);
    }
  }

  const fallback = String(fallbackName ?? "").trim();
  if (fallback) return fallback;
  return mid ? `成员 ${mid}` : "未知成员";
}
