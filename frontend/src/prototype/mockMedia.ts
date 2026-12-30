export type MockGroupId = "nogizaka" | "sakurazaka" | "hinatazaka";

const GROUP_PALETTE: Record<
  MockGroupId,
  { c1: string; c2: string; c3: string; accent: string; label: string }
> = {
  nogizaka: {
    c1: "#f3ecf9",
    c2: "#cbb4e3",
    c3: "#6c46a8",
    accent: "#7c4da8",
    label: "乃木坂46",
  },
  sakurazaka: {
    c1: "#fceef4",
    c2: "#f0bdd0",
    c3: "#c94e82",
    accent: "#d96b98",
    label: "櫻坂46",
  },
  hinatazaka: {
    c1: "#eaf5fc",
    c2: "#b4dcf2",
    c3: "#1d87c4",
    accent: "#3b99d4",
    label: "日向坂46",
  },
};

function escXml(str: string): string {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function toDataUri(svg: string): string {
  return `data:image/svg+xml;charset=UTF-8,${encodeURIComponent(svg)}`;
}

export function makePhotoSvgMarkup(opts: {
  group: MockGroupId;
  title: string;
  subtitle?: string;
  width?: number;
  height?: number;
  tag?: string;
  variant?: number;
}): string {
  const p = GROUP_PALETTE[opts.group];
  const w = opts.width ?? 600;
  const h = opts.height ?? 800;
  const v = (opts.variant ?? 0) % 3;
  const cx1 = v === 0 ? "22%" : v === 1 ? "78%" : "48%";
  const cy1 = v === 0 ? "24%" : v === 1 ? "22%" : "18%";
  const cx2 = v === 0 ? "82%" : v === 1 ? "18%" : "76%";
  const cy2 = v === 0 ? "78%" : v === 1 ? "80%" : "74%";
  const fontSize = Math.round(Math.min(w, h) * 0.085);
  const subSize = Math.round(Math.min(w, h) * 0.042);

  return `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="${p.c1}"/>
      <stop offset="55%" stop-color="${p.c2}"/>
      <stop offset="100%" stop-color="${p.c3}" stop-opacity="0.82"/>
    </linearGradient>
    <radialGradient id="g1" cx="${cx1}" cy="${cy1}" r="58%">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="0.62"/>
      <stop offset="100%" stop-color="#ffffff" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="g2" cx="${cx2}" cy="${cy2}" r="52%">
      <stop offset="0%" stop-color="${p.c3}" stop-opacity="0.48"/>
      <stop offset="100%" stop-color="${p.c3}" stop-opacity="0"/>
    </radialGradient>
  </defs>
  <rect width="${w}" height="${h}" fill="url(#bg)"/>
  <rect width="${w}" height="${h}" fill="url(#g1)"/>
  <rect width="${w}" height="${h}" fill="url(#g2)"/>
  <circle cx="${Math.round(w * (v === 1 ? 0.25 : 0.76))}" cy="${Math.round(h * 0.26)}" r="${Math.round(Math.min(w, h) * 0.24)}" fill="#ffffff" fill-opacity="0.22"/>
  <path d="M ${Math.round(w * 0.08)} ${Math.round(h * 0.84)} Q ${Math.round(w * 0.5)} ${Math.round(h * (v === 2 ? 0.58 : 0.66))} ${Math.round(w * 0.92)} ${Math.round(h * 0.84)} L ${Math.round(w * 0.92)} ${h} L ${Math.round(w * 0.08)} ${h} Z" fill="#ffffff" fill-opacity="0.16"/>
  ${
    opts.tag
      ? `<g transform="translate(${Math.round(w * 0.06)}, ${Math.round(h * 0.055)})">
    <rect width="${Math.max(78, opts.tag.length * 14 + 28)}" height="28" rx="14" fill="rgba(20,16,28,0.48)"/>
    <text x="14" y="18.5" font-family="PingFang SC, Noto Sans SC, sans-serif" font-size="12" font-weight="600" fill="#ffffff" letter-spacing="0.06em">${escXml(opts.tag)}</text>
  </g>`
      : ""
  }
  <g transform="translate(${Math.round(w * 0.07)}, ${Math.round(h * 0.84)})">
    <text x="0" y="0" font-family="PingFang SC, Noto Sans SC, sans-serif" font-size="${fontSize}" font-weight="700" fill="rgba(255,255,255,0.96)">${escXml(opts.title)}</text>
    <text x="0" y="${Math.round(subSize * 1.45)}" font-family="PingFang SC, Noto Sans SC, sans-serif" font-size="${subSize}" font-weight="500" fill="rgba(255,255,255,0.82)">${escXml(opts.subtitle ?? p.label)}</text>
  </g>
</svg>`;
}

export function makePhotoSvg(opts: {
  group: MockGroupId;
  title: string;
  subtitle?: string;
  width?: number;
  height?: number;
  tag?: string;
  variant?: number;
}): string {
  return toDataUri(makePhotoSvgMarkup(opts));
}

export function makeAvatarSvg(group: MockGroupId, initials: string): string {
  const p = GROUP_PALETTE[group];
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="128" height="128" viewBox="0 0 128 128">
  <defs>
    <linearGradient id="ag" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="${p.c2}"/>
      <stop offset="100%" stop-color="${p.c3}"/>
    </linearGradient>
  </defs>
  <rect width="128" height="128" rx="64" fill="url(#ag)"/>
  <circle cx="42" cy="36" r="30" fill="#ffffff" fill-opacity="0.22"/>
  <text x="64" y="77" text-anchor="middle" font-family="PingFang SC, Noto Sans SC, sans-serif" font-size="42" font-weight="700" fill="#ffffff">${escXml(initials.slice(0, 2))}</text>
</svg>`;
  return toDataUri(svg);
}

export function makeQrSvg(): string {
  const cells: string[] = [];
  const size = 21;
  const cell = 8;
  const pad = 16;
  const finder = (ox: number, oy: number) => {
    cells.push(`<rect x="${pad + ox * cell}" y="${pad + oy * cell}" width="${7 * cell}" height="${7 * cell}" fill="#141824"/>`);
    cells.push(`<rect x="${pad + (ox + 1) * cell}" y="${pad + (oy + 1) * cell}" width="${5 * cell}" height="${5 * cell}" fill="#ffffff"/>`);
    cells.push(`<rect x="${pad + (ox + 2) * cell}" y="${pad + (oy + 2) * cell}" width="${3 * cell}" height="${3 * cell}" fill="#141824"/>`);
  };
  finder(0, 0);
  finder(size - 7, 0);
  finder(0, size - 7);
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      const inFinder =
        (x < 8 && y < 8) || (x >= size - 8 && y < 8) || (x < 8 && y >= size - 8);
      if (inFinder) continue;
      if ((x * 7 + y * 13 + x * y) % 3 === 0 || (x === 6 && y % 2 === 0) || (y === 6 && x % 2 === 0)) {
        cells.push(`<rect x="${pad + x * cell}" y="${pad + y * cell}" width="${cell}" height="${cell}" fill="#141824"/>`);
      }
    }
  }
  const dim = size * cell + pad * 2;
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${dim}" height="${dim}" viewBox="0 0 ${dim} ${dim}">
  <rect width="${dim}" height="${dim}" rx="12" fill="#ffffff"/>
  ${cells.join("")}
  <text x="${dim / 2}" y="${dim - 4}" text-anchor="middle" font-family="sans-serif" font-size="9" fill="#64748b">PROTOTYPE QR</text>
</svg>`;
}

export function makeBlogCardSvg(title: string, member: string, group: MockGroupId): string {
  const p = GROUP_PALETTE[group];
  return `<svg xmlns="http://www.w3.org/2000/svg" width="720" height="1080" viewBox="0 0 720 1080">
  <rect width="720" height="1080" fill="#faf9f6"/>
  <rect x="36" y="36" width="648" height="1008" rx="20" fill="#ffffff" stroke="rgba(28,25,38,0.09)"/>
  <rect x="36" y="36" width="648" height="10" rx="5" fill="${p.accent}"/>
  <text x="72" y="106" font-family="PingFang SC, Noto Sans SC, sans-serif" font-size="16" font-weight="700" fill="${p.accent}" letter-spacing="0.14em">${escXml(p.label)} · BLOG CARD</text>
  <text x="72" y="168" font-family="PingFang SC, Noto Sans SC, sans-serif" font-size="34" font-weight="700" fill="#1c1926">${escXml(title)}</text>
  <text x="72" y="214" font-family="PingFang SC, Noto Sans SC, sans-serif" font-size="20" fill="#64748b">${escXml(member)} · 2026.12.28</text>
  <rect x="72" y="260" width="576" height="360" rx="14" fill="${p.c1}"/>
  <text x="360" y="452" text-anchor="middle" font-family="PingFang SC, Noto Sans SC, sans-serif" font-size="26" font-weight="600" fill="${p.c3}">原型预览长图（模拟渲染）</text>
  <text x="72" y="690" font-family="PingFang SC, Noto Sans SC, sans-serif" font-size="22" fill="#2e2a38">这是一份用于 UI 原型评审的博客长图导出预览，</text>
  <text x="72" y="732" font-family="PingFang SC, Noto Sans SC, sans-serif" font-size="22" fill="#2e2a38">真实环境由后端渲染生成高清 PNG 供下载或推送。</text>
  <text x="72" y="998" font-family="monospace" font-size="15" fill="#94a3b8">sakamichi-archive.example</text>
</svg>`;
}

/** Tiny valid 0.1s silent mono 8kHz PCM WAV data URI for <audio> previews */
export const SILENT_WAV_DATA_URI =
  "data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAQB8AAIA+AAACABAAZGF0YQAAAAA=";
