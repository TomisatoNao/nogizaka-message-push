export const ACCOUNT_ID_REGEX = /^[a-z][a-z0-9_]{0,31}$/;

export const ACCOUNT_GROUP_PREFIX: Record<string, string> = {
  nogizaka46: "nogi",
  sakurazaka46: "sakura",
  hinatazaka46: "hinata",
  yodel: "yodel",
};

const ID_ALPHABET = "abcdefghijklmnopqrstuvwxyz0123456789";

function randomSuffix(length = 6): string {
  const cryptoObj = typeof globalThis !== "undefined" ? globalThis.crypto : undefined;
  let out = "";
  if (cryptoObj && typeof cryptoObj.getRandomValues === "function") {
    const buf = new Uint32Array(length);
    cryptoObj.getRandomValues(buf);
    for (let i = 0; i < length; i++) {
      out += ID_ALPHABET[buf[i] % ID_ALPHABET.length];
    }
    return out;
  }
  for (let i = 0; i < length; i++) {
    out += ID_ALPHABET[Math.floor(Math.random() * ID_ALPHABET.length)];
  }
  return out;
}

export function isValidAccountId(value: string): boolean {
  return ACCOUNT_ID_REGEX.test(value.trim());
}

export function validateAccountDisplayName(value: string): string | null {
  const trimmed = value.trim();
  if (!trimmed) return "请输入账号名称";
  if (/[\r\n]/.test(value)) return "账号名称不能包含换行";
  if (trimmed.length > 64) return "账号名称最多 64 个字符";
  return null;
}

export function generateUniqueAccountId(group: string, existingIds: Iterable<string>): string {
  const prefix = ACCOUNT_GROUP_PREFIX[group] || "acc";
  const taken = new Set<string>();
  for (const rawId of existingIds) {
    const id = String(rawId ?? "").trim();
    if (id) {
      taken.add(id);
      taken.add(id.toLowerCase());
    }
  }
  for (let attempt = 0; attempt < 64; attempt++) {
    const candidate = `${prefix}_${randomSuffix(6)}`;
    if (!taken.has(candidate) && !taken.has(candidate.toLowerCase())) {
      return candidate;
    }
  }
  // Deterministic fallback if random collisions somehow exhaust attempts
  let seq = 1;
  while (taken.has(`${prefix}_${seq}`) || taken.has(`${prefix}_${seq}`.toLowerCase())) {
    seq += 1;
  }
  return `${prefix}_${seq}`;
}

export function resolveAccountDisplayName(accounts: unknown, accountId: string): string {
  const id = String(accountId ?? "").trim();
  if (!id) return "";
  if (accounts && typeof accounts === "object") {
    const acc = (accounts as Record<string, unknown>)[id];
    if (acc && typeof acc === "object") {
      const name = String((acc as Record<string, unknown>).name ?? "").trim();
      if (name) return name;
    }
  }
  return id;
}
