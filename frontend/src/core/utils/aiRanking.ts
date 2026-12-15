import type { AiProviderConfig, AiRouteEntry, AiScenarioKey } from "@/core/stores/admin";

export interface RouteProbeStatus {
  ok: boolean;
  label: string;
  detail: string;
}

export interface SmartRankSummary {
  strategyLabel: string;
  entries: AiRouteEntry[];
}

const FLAGSHIP_MODEL_ORDER: Array<[RegExp, number]> = [
  [/gemini-4-neon\b/i, 100],
  [/gemini-4-carbon\b/i, 96],
  [/gemini-4-argon\b/i, 92],
  [/claude-(?:opus|sonnet)-4[.-][6-9]/i, 95],
  [/claude-opus-4/i, 93],
  [/gpt-5(?!.*(?:mini|nano))/i, 92],
  [/gemini-4-hydrogen\b/i, 88],
  [/gemini-3[.-]\d+-pro\b/i, 86],
  [/gemini-3-pro\b/i, 84],
  [/gemini-pro-latest\b/i, 82],
  [/gemini-2[.-]5-pro\b/i, 80],
  [/claude-sonnet-4/i, 86],
  [/deepseek-reasoner|deepseek-r1/i, 84],
  [/qwen3?-max/i, 80],
  [/grok-[34]/i, 80],
  [/^o[134](?:$|[-.])/i, 82],
];

const LITE_HIGH_QUOTA_RE =
  /(?:(?:^|[-_/])(?:flash-lite|nano|mini|haiku)(?:$|[-_.])|glm-4-flash|glm-4\.5-air|deepseek-chat|qwen.*(?:turbo|flash)|mimo.*flash|hunyuan-lite)/i;

const FLASH_FAST_RE = /(?:^|[-_/])flash(?:$|[-_.])|gpt-4o\b|kimi-|minimax-/i;

const SCARCE_FLAGSHIP_RE =
  /(?:gemini-4-(?:neon|carbon|argon)|(?:^|[-_/])pro(?:$|[-_.])|opus|deepseek-reasoner|deepseek-r1|^o[134](?:$|[-.])|gpt-5(?!.*(?:mini|nano)))/i;

function extractVersionScore(model: string): number {
  const m = model.match(/(\d+)(?:[.-](\d+))?/);
  if (!m) return 0;
  const major = Number(m[1] || 0);
  const minor = Number(m[2] || 0);
  return major * 10 + Math.min(minor, 9);
}

function qualityScore(model: string): number {
  const norm = model.trim().toLowerCase();
  for (const [re, score] of FLAGSHIP_MODEL_ORDER) {
    if (re.test(norm)) return score;
  }
  if (LITE_HIGH_QUOTA_RE.test(norm)) {
    return 30 + extractVersionScore(norm) * 0.4;
  }
  if (FLASH_FAST_RE.test(norm)) {
    return 55 + extractVersionScore(norm) * 0.4;
  }
  return 50 + extractVersionScore(norm) * 0.3;
}

function quotaSpeedScore(model: string, provider: AiProviderConfig | undefined, forChat: boolean): number {
  const norm = model.trim().toLowerCase();
  const isGemini = (provider?.preset || "").toLowerCase() === "gemini" || norm.startsWith("gemini");
  const isCustomOrNonGemini = Boolean(provider) && !isGemini;

  // High-RPD lite models (e.g., gemini-3.5-flash-lite / 3.1-flash-lite = 500 RPD) lead high-frequency message traffic
  if (LITE_HIGH_QUOTA_RE.test(norm)) {
    const base = forChat && isCustomOrNonGemini ? 96 : 92;
    return base + extractVersionScore(norm) * 0.25;
  }
  // For QQ chat, fast non-Gemini gateways (CPA / DeepSeek / GPT-mini / Claude) or fast Flash models rank high
  if (forChat && isCustomOrNonGemini && !SCARCE_FLAGSHIP_RE.test(norm)) {
    return 94 + extractVersionScore(norm) * 0.2;
  }
  if (FLASH_FAST_RE.test(norm) && !SCARCE_FLAGSHIP_RE.test(norm)) {
    return 74 + extractVersionScore(norm) * 0.25;
  }
  if (/gemini-4-hydrogen\b/i.test(norm)) {
    return 62;
  }
  if (SCARCE_FLAGSHIP_RE.test(norm)) {
    // Keep scarce 20-RPD flagships at the tail as fallback
    return 25 + qualityScore(norm) * 0.2;
  }
  return 65 + extractVersionScore(norm) * 0.2;
}

function taggingScore(model: string): number {
  const norm = model.trim().toLowerCase();
  if (/gemini.*flash-lite/i.test(norm)) return 92 + extractVersionScore(norm) * 0.2;
  if (/gemini.*flash|gpt-4o-mini|gpt-4o|qwen.*vl|glm-4v|claude-sonnet/i.test(norm)) {
    return 86 + extractVersionScore(norm) * 0.2;
  }
  if (/gemini/i.test(norm)) return 75 + extractVersionScore(norm) * 0.2;
  return 40;
}

export function isVoiceCapableProvider(
  provider: AiProviderConfig | undefined,
  model = "",
): boolean {
  if (!provider) {
    return model.trim().toLowerCase().startsWith("gemini");
  }
  const preset = (provider.preset || "").trim().toLowerCase();
  const protocol = (provider.protocol || "").trim().toLowerCase();
  const baseUrl = (provider.base_url || "").trim();
  if (protocol === "gemini" || preset === "gemini") return true;
  if (preset === "deepseek") return true;
  return /^https?:\/\/api\.deepseek\.com(?:\/|$)/i.test(baseUrl);
}

function voiceScore(model: string, provider: AiProviderConfig | undefined): number {
  const norm = model.trim().toLowerCase();
  if (!isVoiceCapableProvider(provider, model)) return 10;
  const preset = (provider?.preset || "").trim().toLowerCase();
  const baseUrl = (provider?.base_url || "").trim();
  if (preset === "deepseek" || /^https?:\/\/api\.deepseek\.com(?:\/|$)/i.test(baseUrl)) {
    return 98;
  }
  if (/gemini-2[.-]5-flash\b/i.test(norm)) return 95;
  if (/gemini-3[.-]1-flash-lite\b/i.test(norm)) return 90;
  if (/flash-lite/i.test(norm)) return 85 + extractVersionScore(norm) * 0.2;
  if (/flash/i.test(norm)) return 88 + extractVersionScore(norm) * 0.2;
  return 75 + extractVersionScore(norm) * 0.2;
}

export const SCENARIO_RANK_STRATEGIES: Record<AiScenarioKey, { label: string; hint: string }> = {
  message: {
    label: "高频配额与速度优先",
    hint: "大配额快模型（如 flash-lite 500 RPD）排前扛日常流量，20 RPD 旗舰沉后兜底",
  },
  blog: {
    label: "翻译质量旗舰优先",
    hint: "高质量旗舰（4-neon / 4-carbon / Pro / Claude / GPT-5）顶置保长文质量，Flash/Lite 兜底",
  },
  chat: {
    label: "响应速度与配额均衡优先",
    hint: "快响应且高额度模型优先，避免群聊高频对话耗尽 20 RPD 旗舰配额",
  },
  tagging: {
    label: "视觉识图快模型优先",
    hint: "优先排布支持 Vision 的轻量多模态模型",
  },
  voice: {
    label: "原生音频 / 官方 ASR 优先",
    hint: "优先排布 DeepSeek 官方 ASR 与高稳定性 Gemini Flash 模型（不支持音频的渠道自动垫底）",
  },
};

export function smartRankScenarioRoutes(
  scenario: AiScenarioKey,
  entries: AiRouteEntry[],
  providers: AiProviderConfig[],
  probeResults: Record<string, RouteProbeStatus> = {},
): SmartRankSummary {
  const provById = new Map(providers.map((p) => [p.id, p]));

  const decorated = entries.map((entry, originalIndex) => {
    const prov = provById.get(entry.provider_id);
    const probe = probeResults[`${entry.provider_id}::${entry.model}`];
    const providerDisabled = prov?.enabled === false;
    const enabledRank = entry.enabled === false || providerDisabled ? 0 : 1;
    // Probed failures always sink below untested/healthy items; probed healthy gets a slight tie-break boost
    const healthRank = probe ? (probe.ok ? 2 : 0) : 1;

    let scenarioScore = 0;
    if (scenario === "blog") {
      scenarioScore = qualityScore(entry.model);
      // Slight preference for primary key on ties in blog quality mode
      if (entry.provider_id.includes("primary")) scenarioScore += 1.5;
    } else if (scenario === "message") {
      scenarioScore = quotaSpeedScore(entry.model, prov, false);
    } else if (scenario === "chat") {
      scenarioScore = quotaSpeedScore(entry.model, prov, true);
    } else if (scenario === "tagging") {
      scenarioScore = taggingScore(entry.model);
    } else {
      scenarioScore = voiceScore(entry.model, prov);
    }

    return {
      entry,
      originalIndex,
      enabledRank,
      healthRank,
      scenarioScore,
    };
  });

  decorated.sort((a, b) => {
    if (b.enabledRank !== a.enabledRank) return b.enabledRank - a.enabledRank;
    // Sink explicitly failed probes (0) below both healthy (2) and untested (1)
    const aFailed = a.healthRank === 0 ? 0 : 1;
    const bFailed = b.healthRank === 0 ? 0 : 1;
    if (bFailed !== aFailed) return bFailed - aFailed;
    if (Math.abs(b.scenarioScore - a.scenarioScore) > 0.01) {
      return b.scenarioScore - a.scenarioScore;
    }
    if (b.healthRank !== a.healthRank) return b.healthRank - a.healthRank;
    return a.originalIndex - b.originalIndex;
  });

  return {
    strategyLabel: SCENARIO_RANK_STRATEGIES[scenario].label,
    entries: decorated.map((d) => ({ ...d.entry })),
  };
}
