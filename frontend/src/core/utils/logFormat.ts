export type LogLevel = "ERROR" | "WARN" | "INFO" | "DEBUG";
export type LogLevelFilter = "ALL" | LogLevel;
export type LogSource = "live" | "issues" | "system" | "error" | "audit" | "response";

export interface RawMemoryLogEntry {
  seq?: number;
  ts?: string;
  ts_iso?: string;
  level?: string;
  text?: string;
  count?: number;
}

export interface LogStats {
  total: number;
  error: number;
  warn: number;
  info: number;
  debug: number;
  buffered: number;
  issues_buffered: number;
}

export interface LogEntry {
  key: string;
  seq?: number;
  ts: string;
  tsIso?: string;
  level: LogLevel;
  text: string;
  count?: number;
  raw?: string;
}

export const LOG_SOURCE_OPTIONS: ReadonlyArray<{
  value: LogSource;
  label: string;
  supportsStream: boolean;
  description: string;
}> = [
  { value: "live", label: "内存实时流 (live)", supportsStream: true, description: "全部级别内存缓冲，支持 SSE 实时推流" },
  { value: "issues", label: "异常与告警 (issues)", supportsStream: true, description: "独立 WARN/ERROR 缓冲，不被 DEBUG 冲刷" },
  { value: "system", label: "系统日志 (system)", supportsStream: false, description: "滚动文件 logs/system_info.log（含镜像 ERROR）" },
  { value: "error", label: "错误日志 (error)", supportsStream: false, description: "滚动文件 logs/error.log" },
  { value: "audit", label: "审计日志 (audit)", supportsStream: false, description: "管理端操作审计 logs/audit.jsonl" },
  { value: "response", label: "接口响应 (response)", supportsStream: false, description: "上游接口响应摘要 logs/response.log" },
];

export const LOG_LEVEL_OPTIONS: ReadonlyArray<{ value: LogLevelFilter; label: string }> = [
  { value: "ALL", label: "全部" },
  { value: "ERROR", label: "ERROR" },
  { value: "WARN", label: "WARN" },
  { value: "INFO", label: "INFO" },
  { value: "DEBUG", label: "DEBUG" },
];

export function isLogSource(value: string): value is LogSource {
  return LOG_SOURCE_OPTIONS.some((opt) => opt.value === value);
}

export function isStreamableLogSource(source: LogSource): boolean {
  return source === "live" || source === "issues";
}

export function normalizeLogLevel(raw?: string | null): LogLevel | null {
  const up = String(raw ?? "").trim().toUpperCase();
  if (up === "ERROR" || up === "CRITICAL" || up === "FATAL") return "ERROR";
  if (up === "WARN" || up === "WARNING") return "WARN";
  if (up === "INFO") return "INFO";
  if (up === "DEBUG") return "DEBUG";
  return null;
}

export function inferLogLevel(text: string, source?: LogSource): LogLevel {
  if (source === "error") return "ERROR";
  const up = text.toUpperCase();
  if (
    up.includes("[ERROR]") ||
    up.includes("[CRITICAL]") ||
    text.includes("❌") ||
    text.includes("🚨") ||
    /\bERROR\b/.test(up) ||
    /\bTRACEBACK\b/.test(up)
  ) {
    return "ERROR";
  }
  if (up.includes("[WARN]") || up.includes("[WARNING]") || text.includes("⚠️") || text.includes("⚠")) {
    return "WARN";
  }
  if (up.includes("[DEBUG]")) {
    return "DEBUG";
  }
  return "INFO";
}

export function normalizeMemoryLogEntry(raw: RawMemoryLogEntry, fallbackIndex = 0): LogEntry {
  const text = String(raw.text ?? "").trimEnd();
  const ts = String(raw.ts ?? "").trim();
  const level = normalizeLogLevel(raw.level) ?? inferLogLevel(text);
  const seq = typeof raw.seq === "number" && Number.isFinite(raw.seq) ? raw.seq : undefined;
  const count =
    typeof raw.count === "number" && Number.isFinite(raw.count) && raw.count > 1
      ? Math.floor(raw.count)
      : undefined;
  return {
    key: seq !== undefined ? `seq-${seq}` : `mem-${fallbackIndex}-${ts}`,
    seq,
    ts,
    tsIso: typeof raw.ts_iso === "string" ? raw.ts_iso : undefined,
    level,
    text,
    ...(count !== undefined ? { count } : {}),
  };
}

function formatAuditJsonLine(line: string, index: number): LogEntry | null {
  const trimmed = line.trim();
  if (!trimmed.startsWith("{") || !trimmed.endsWith("}")) return null;
  try {
    const obj = JSON.parse(trimmed) as Record<string, unknown>;
    const rawTs = String(obj.ts ?? obj.timestamp ?? obj.time ?? "").trim();
    const ts = rawTs.includes("T") ? rawTs.replace("T", " ").replace(/\.\d+/, "").replace(/Z$/, "") : rawTs;
    const action = String(obj.action ?? obj.event ?? obj.op ?? "audit").trim();
    const actor = String(obj.actor ?? obj.user ?? obj.username ?? "").trim();
    const ip = String(obj.ip ?? obj.client_ip ?? "").trim();
    const target = String(obj.target ?? obj.resource ?? obj.path ?? "").trim();
    const detail = String(obj.detail ?? obj.message ?? obj.reason ?? "").trim();
    const okFlag = obj.ok;
    const status = obj.status;
    const failed =
      okFlag === false ||
      (typeof status === "number" && status >= 400) ||
      String(obj.result ?? "").toLowerCase() === "failed" ||
      String(obj.result ?? "").toLowerCase() === "denied";

    const parts: string[] = [];
    if (actor) parts.push(actor);
    parts.push(action);
    if (target) parts.push(`→ ${target}`);
    if (detail) parts.push(`| ${detail}`);
    if (ip) parts.push(`(${ip})`);

    return {
      key: `audit-${index}-${ts}`,
      ts,
      level: failed ? "WARN" : "INFO",
      text: parts.join(" "),
      raw: line,
    };
  } catch {
    return null;
  }
}

// Matches "[2026-12-08 01:41:02] [INFO] msg" or "[01:41:02] [WARN] msg"
const FILE_LINE_WITH_LEVEL_RE = /^\[([0-9T:\-.\s]+)\]\s*\[([A-Za-z]+)\]\s?(.*)$/;
// Matches legacy "[2026-12-08 01:41:02] msg" without level tag
const FILE_LINE_LEGACY_TS_RE = /^\[([0-9T:\-.\s]+)\]\s?(.*)$/;

export function parseFileLogLine(line: string, source: LogSource, index: number): LogEntry {
  if (source === "audit") {
    const auditEntry = formatAuditJsonLine(line, index);
    if (auditEntry) return auditEntry;
  }

  const withLevel = FILE_LINE_WITH_LEVEL_RE.exec(line);
  if (withLevel) {
    const ts = withLevel[1].trim();
    const parsedLevel = normalizeLogLevel(withLevel[2]);
    const text = withLevel[3].trimEnd();
    return {
      key: `${source}-${index}-${ts}`,
      ts,
      level: parsedLevel ?? inferLogLevel(text, source),
      text,
      raw: line,
    };
  }

  const legacyTs = FILE_LINE_LEGACY_TS_RE.exec(line);
  if (legacyTs) {
    const ts = legacyTs[1].trim();
    const text = legacyTs[2].trimEnd();
    return {
      key: `${source}-${index}-${ts}`,
      ts,
      level: inferLogLevel(text, source),
      text,
      raw: line,
    };
  }

  return {
    key: `${source}-${index}`,
    ts: "",
    level: inferLogLevel(line, source),
    text: line,
    raw: line,
  };
}

export function filterLogEntries(
  entries: ReadonlyArray<LogEntry>,
  options: { level: LogLevelFilter; keyword: string },
): LogEntry[] {
  const kw = options.keyword.trim().toLowerCase();
  const targetLevel = options.level;
  if (targetLevel === "ALL" && !kw) return [...entries];
  return entries.filter((entry) => {
    if (targetLevel !== "ALL" && entry.level !== targetLevel) return false;
    if (kw) {
      const hay = `${entry.ts} ${entry.level} ${entry.text}`.toLowerCase();
      if (!hay.includes(kw)) return false;
    }
    return true;
  });
}

export function countEntriesByLevel(entries: ReadonlyArray<LogEntry>): Record<LogLevel, number> {
  const counts: Record<LogLevel, number> = { ERROR: 0, WARN: 0, INFO: 0, DEBUG: 0 };
  for (const entry of entries) {
    counts[entry.level] = (counts[entry.level] ?? 0) + 1;
  }
  return counts;
}

export function formatLogEntryPlain(entry: LogEntry): string {
  const tsPart = entry.ts ? `[${entry.ts}] ` : "";
  const countPart = entry.count && entry.count > 1 ? ` (×${entry.count})` : "";
  return `${tsPart}[${entry.level}] ${entry.text}${countPart}`;
}
