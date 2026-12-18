export interface BlogMediaSource {
  images?: string[];
  resolved_images?: string[];
  images_json?: string;
  image_paths_json?: string;
}

export interface BlogContentBlock {
  type?: string;
  jp?: string;
  zh?: string;
  src?: string;
}

export type BlogReadMode = "ja-zh" | "zh-ja" | "ja-only" | "zh-only";

export interface BlogImgMapper {
  resolveSlot(slotIdx: number, rawSrc?: string): string;
  getUnplacedImgs(): string[];
}

function escapeHtml(value: string): string {
  return value
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function parseJsonStringList(raw: unknown): string[] {
  if (Array.isArray(raw)) {
    return raw.map((item) => String(item || "").trim()).filter(Boolean);
  }
  if (typeof raw === "string" && raw.trim()) {
    try {
      const parsed = JSON.parse(raw);
      if (Array.isArray(parsed)) {
        return parsed.map((item) => String(item || "").trim()).filter(Boolean);
      }
    } catch {
      return [];
    }
  }
  return [];
}

export function resolveBlogImgUrl(pathOrUrl: string): string {
  const s = String(pathOrUrl || "").trim();
  if (!s) return "";
  if (/^(https?:\/\/|\/api\/|\/blog_media\/|\/media\/)/i.test(s)) return s;
  const clean = s
    .replace(/\\/g, "/")
    .replace(/^data\/blog_images\//i, "")
    .replace(/^\/+/, "");
  return (
    "/api/archive/blog_media/" +
    clean
      .split("/")
      .filter(Boolean)
      .map(encodeURIComponent)
      .join("/")
  );
}

export function collectResolvedBlogImages(blog: BlogMediaSource | null | undefined): string[] {
  if (!blog) return [];
  let raw: unknown[] = [];
  if (Array.isArray(blog.resolved_images) && blog.resolved_images.length) {
    raw = blog.resolved_images;
  } else if (Array.isArray(blog.images) && blog.images.length) {
    raw = blog.images;
  } else if (blog.image_paths_json) {
    raw = parseJsonStringList(blog.image_paths_json);
  }
  if (!raw.length && blog.images_json) {
    raw = parseJsonStringList(blog.images_json);
  }
  return raw.map((item) => resolveBlogImgUrl(String(item || ""))).filter(Boolean);
}

function normUrlKey(raw: string): string {
  const s = String(raw || "").trim();
  if (!s) return "";
  try {
    return decodeURIComponent(s);
  } catch {
    return s;
  }
}

interface MapperEntry {
  url: string;
  resolvedIdx: number;
}

export function buildBlogImgMapper(
  blog: BlogMediaSource | null | undefined,
  resolvedImgs: string[],
  totalImgSlots: number,
): BlogImgMapper {
  const remoteList = parseJsonStringList(blog?.images_json);
  const localList = parseJsonStringList(blog?.image_paths_json);
  const resolvedByNorm = new Map<string, number>();
  resolvedImgs.forEach((u, idx) => {
    const k = normUrlKey(u);
    if (k && !resolvedByNorm.has(k)) {
      resolvedByNorm.set(k, idx);
    }
  });

  const hasBackendResolved = Boolean(
    Array.isArray(blog?.resolved_images) &&
      blog.resolved_images.length > 0 &&
      resolvedImgs.length >= remoteList.length,
  );

  const bySlot = new Map<number, MapperEntry>();
  localList.forEach((p, locIdx) => {
    const base = p.replace(/\\/g, "/").split("/").pop() || "";
    const m = base.match(/^0*(\d+)(?:_hq)?\.[a-z0-9]+$/i);
    if (m) {
      const slot = Number(m[1]) - 1;
      const resolved = resolveBlogImgUrl(p);
      if (slot >= 0 && resolved && !bySlot.has(slot)) {
        const idxFromNorm = resolvedByNorm.get(normUrlKey(resolved));
        const resolvedIdx =
          idxFromNorm !== undefined
            ? idxFromNorm
            : localList.length === resolvedImgs.length
              ? locIdx
              : -1;
        bySlot.set(slot, { url: resolved, resolvedIdx });
      }
    }
  });

  const slotCount = Math.max(totalImgSlots, remoteList.length);
  const isSparseNumbered = Boolean(
    !hasBackendResolved &&
      resolvedImgs.length > 0 &&
      resolvedImgs.length < slotCount &&
      localList.length === resolvedImgs.length &&
      bySlot.size === localList.length &&
      Array.from(bySlot.keys()).every((k) => k >= 0 && k < slotCount),
  );

  const exactMap = new Map<string, MapperEntry>();
  const setExactIfAbsent = (key: string, entry: MapperEntry) => {
    if (key && !exactMap.has(key)) {
      exactMap.set(key, entry);
    }
  };

  if (hasBackendResolved) {
    const maxLen = Math.max(remoteList.length, resolvedImgs.length);
    for (let i = 0; i < maxLen; i += 1) {
      const rem = remoteList[i] || "";
      const resolvedUrl = resolvedImgs[i] || "";
      const target = resolvedUrl || (/^https?:\/\//i.test(rem) ? rem : "");
      if (!target) continue;
      const entry: MapperEntry = {
        url: target,
        resolvedIdx: i < resolvedImgs.length ? i : -1,
      };
      if (rem) {
        setExactIfAbsent(rem, entry);
        setExactIfAbsent(normUrlKey(rem), entry);
        try {
          const u = new URL(rem, "https://dummy.local");
          const pathKey = u.pathname + u.search;
          setExactIfAbsent(pathKey, entry);
          setExactIfAbsent(normUrlKey(pathKey), entry);
        } catch {
          // ignore invalid relative URL
        }
      }
    }
    // Register target/local keys after all remoteList keys so a target URL never shadows a rem key
    for (let i = 0; i < maxLen; i += 1) {
      const rem = remoteList[i] || "";
      const resolvedUrl = resolvedImgs[i] || "";
      const target = resolvedUrl || (/^https?:\/\//i.test(rem) ? rem : "");
      if (!target) continue;
      const entry: MapperEntry = {
        url: target,
        resolvedIdx: i < resolvedImgs.length ? i : -1,
      };
      setExactIfAbsent(target, entry);
      setExactIfAbsent(normUrlKey(target), entry);
      if (i < localList.length && localList[i] && localList.length === resolvedImgs.length) {
        const locUrl = resolveBlogImgUrl(localList[i]);
        setExactIfAbsent(localList[i], entry);
        setExactIfAbsent(locUrl, entry);
        setExactIfAbsent(normUrlKey(locUrl), entry);
      }
    }
    for (const p of localList) {
      const locUrl = resolveBlogImgUrl(p);
      const rIdx = resolvedByNorm.get(normUrlKey(locUrl));
      if (rIdx !== undefined && resolvedImgs[rIdx]) {
        const entry: MapperEntry = { url: resolvedImgs[rIdx], resolvedIdx: rIdx };
        setExactIfAbsent(p, entry);
        setExactIfAbsent(locUrl, entry);
        setExactIfAbsent(normUrlKey(locUrl), entry);
      }
    }
  } else {
    const maxLen = Math.max(remoteList.length, localList.length);
    for (let i = 0; i < maxLen; i += 1) {
      const rem = remoteList[i] || "";
      const sparseHit = isSparseNumbered ? bySlot.get(i) : undefined;
      const loc = isSparseNumbered
        ? sparseHit?.url || ""
        : localList[i]
          ? resolveBlogImgUrl(localList[i])
          : "";
      const target = loc || (/^https?:\/\//i.test(rem) ? rem : "");
      if (!target) continue;
      const resolvedIdx = sparseHit
        ? sparseHit.resolvedIdx
        : resolvedByNorm.get(normUrlKey(target)) ?? -1;
      const entry: MapperEntry = { url: target, resolvedIdx };
      if (rem) {
        setExactIfAbsent(rem, entry);
        setExactIfAbsent(normUrlKey(rem), entry);
        try {
          const u = new URL(rem, "https://dummy.local");
          const pathKey = u.pathname + u.search;
          setExactIfAbsent(pathKey, entry);
          setExactIfAbsent(normUrlKey(pathKey), entry);
        } catch {
          // ignore invalid relative URL
        }
      }
    }
  }

  const placedIndices = new Set<number>();
  const placedKeys = new Set<string>();

  const markPlaced = (url: string, resolvedIdx: number, rawSrc?: string) => {
    if (url) {
      placedKeys.add(url);
      placedKeys.add(normUrlKey(url));
    }
    if (rawSrc) {
      placedKeys.add(rawSrc);
      placedKeys.add(normUrlKey(rawSrc));
    }
    if (resolvedIdx >= 0 && resolvedIdx < resolvedImgs.length && resolvedImgs[resolvedIdx]) {
      placedIndices.add(resolvedIdx);
      placedKeys.add(resolvedImgs[resolvedIdx]);
      placedKeys.add(normUrlKey(resolvedImgs[resolvedIdx]));
    }
  };

  const resolveSlot = (slotIdx: number, rawSrc = ""): string => {
    const raw = String(rawSrc || "").trim();
    if (raw) {
      const exactHit = exactMap.get(raw) || exactMap.get(normUrlKey(raw));
      if (exactHit) {
        markPlaced(exactHit.url, exactHit.resolvedIdx, raw);
        return exactHit.url;
      }
      try {
        const u = new URL(raw, "https://dummy.local");
        const pathKey = u.pathname + u.search;
        const pathHit = exactMap.get(pathKey) || exactMap.get(normUrlKey(pathKey));
        if (pathHit) {
          markPlaced(pathHit.url, pathHit.resolvedIdx, raw);
          return pathHit.url;
        }
      } catch {
        // ignore URL parse error
      }
    }

    if (isSparseNumbered) {
      const slotHit = bySlot.get(slotIdx);
      if (slotHit) {
        markPlaced(slotHit.url, slotHit.resolvedIdx, raw);
        return slotHit.url;
      }
      if (/^(https?:\/\/|\/api\/)/i.test(raw)) {
        markPlaced(raw, -1, raw);
        return raw;
      }
      return "";
    }

    if (slotIdx >= 0 && slotIdx < resolvedImgs.length && resolvedImgs[slotIdx]) {
      const idxUrl = resolvedImgs[slotIdx];
      markPlaced(idxUrl, slotIdx, raw);
      return idxUrl;
    }

    if (/^(https?:\/\/|\/api\/)/i.test(raw)) {
      markPlaced(raw, -1, raw);
      return raw;
    }
    return "";
  };

  const getUnplacedImgs = (): string[] =>
    resolvedImgs.filter((u, idx) => {
      if (!u) return false;
      if (placedIndices.has(idx)) return false;
      if (placedKeys.has(u) || placedKeys.has(normUrlKey(u))) return false;
      return true;
    });

  return { resolveSlot, getUnplacedImgs };
}

export function sanitizeInlineStyle(rawStyle: string): string {
  const out: string[] = [];
  for (const part of String(rawStyle || "").split(";")) {
    const colon = part.indexOf(":");
    if (colon <= 0) continue;
    const prop = part.slice(0, colon).trim().toLowerCase();
    const val = part.slice(colon + 1).trim();
    if (
      prop === "color" &&
      /^(?:#[0-9a-f]{3,8}|rgba?\(\s*\d+(?:\.\d+)?\s*(?:,\s*\d+(?:\.\d+)?\s*){2,3}\)|[a-z]{3,20})$/i.test(val)
    ) {
      out.push(`color:${val}`);
    } else if (prop === "text-align" && /^(?:left|center|right)$/i.test(val)) {
      out.push(`text-align:${val.toLowerCase()}`);
    } else if (prop === "font-weight" && /^(?:bold|normal|[1-9]00)$/i.test(val)) {
      out.push(`font-weight:${val.toLowerCase()}`);
    }
  }
  return out.join(";");
}

export function buildBlogImgTag(src: string): string {
  const isGif = /\.gif(?:[?#]|$)/i.test(src);
  const cls = isGif ? ' class="blog-inline-emoji"' : "";
  return `<img src="${escapeHtml(src)}"${cls} alt="" loading="lazy" />`;
}

const ORIGINAL_ALLOWED_TAGS = new Set([
  "P",
  "DIV",
  "BR",
  "HR",
  "SPAN",
  "FONT",
  "B",
  "STRONG",
  "I",
  "EM",
  "U",
  "CENTER",
  "RUBY",
  "RT",
  "RP",
  "A",
  "IMG",
  "BLOCKQUOTE",
  "UL",
  "OL",
  "LI",
]);

function replacePlaceholderImgs(raw: string, mapper: BlogImgMapper): string {
  return raw.replace(/【图片(\d+)】/g, (_match, numStr: string) => {
    const src = mapper.resolveSlot(Number(numStr) - 1, "");
    return src ? `<img src="${escapeHtml(src)}" />` : "";
  });
}

export function sanitizeOriginalBlogHtml(rawHtml: string, mapper: BlogImgMapper): string {
  const raw = String(rawHtml || "");
  if (!raw) return "";

  let input = raw;
  if (!/<img\b/i.test(input) && /【图片\d+】/.test(input)) {
    input = replacePlaceholderImgs(input, mapper);
  }
  const hasBlockOrBr = /<(?:br|p|div)\b/i.test(input);
  const normalized = hasBlockOrBr ? input : input.replace(/\r?\n/g, "<br>");

  if (typeof DOMParser === "undefined" || typeof Node === "undefined") {
    return normalized.replace(
      /<(?!\/?(?:br|p|div|span|em|strong|b|i|u|ruby|rt|rp|img)\b)[^>]*>/gi,
      "",
    );
  }

  const doc = new DOMParser().parseFromString(normalized, "text/html");
  let imgSlot = 0;

  const walk = (node: Node): string => {
    if (node.nodeType === Node.TEXT_NODE) {
      return escapeHtml(node.textContent || "");
    }
    if (node.nodeType !== Node.ELEMENT_NODE) return "";
    const el = node as Element;
    const tag = el.tagName.toUpperCase();
    if (tag === "SCRIPT" || tag === "STYLE" || tag === "NOSCRIPT") return "";
    if (tag === "BR" || tag === "HR") return `<${tag.toLowerCase()}>`;
    if (tag === "IMG") {
      const src = mapper.resolveSlot(imgSlot, el.getAttribute("src") || "");
      imgSlot += 1;
      return src ? buildBlogImgTag(src) : "";
    }
    const inner = Array.from(el.childNodes).map(walk).join("");
    if (!ORIGINAL_ALLOWED_TAGS.has(tag)) return inner;
    if (tag === "A") {
      const hasImgChild = Boolean(el.querySelector("img"));
      const visibleText = (el.textContent || "").replace(/\s+/g, "");
      if (hasImgChild && !visibleText) return inner;
      const href = String(el.getAttribute("href") || "").trim();
      if (!/^https?:\/\//i.test(href)) return inner;
      return `<a href="${escapeHtml(href)}" target="_blank" rel="noopener noreferrer" class="underline text-[var(--skin-accent)] break-all">${inner}</a>`;
    }
    if (tag === "FONT") {
      const c = String(el.getAttribute("color") || "").trim();
      const safeColor = /^(?:#[0-9a-f]{3,8}|[a-z]{3,20})$/i.test(c)
        ? ` style="color:${escapeHtml(c)}"`
        : "";
      return `<span${safeColor}>${inner}</span>`;
    }
    const safeStyle = sanitizeInlineStyle(el.getAttribute("style") || "");
    const styleAttr = safeStyle ? ` style="${escapeHtml(safeStyle)}"` : "";
    return `<${tag.toLowerCase()}${styleAttr}>${inner}</${tag.toLowerCase()}>`;
  };

  return Array.from(doc.body.childNodes).map(walk).join("");
}

function sanitizeFuriganaSnippet(raw: string): string {
  return String(raw || "")
    .replace(/<(?!\/?(?:br|p|em|strong|b|i|ruby|rt|rp)\b)[^>]*>/gi, "")
    .replace(/\r?\n/g, "<br>");
}

export function renderStructuredBlogBlocks(
  blocks: BlogContentBlock[],
  mode: Exclude<BlogReadMode, "ja-only">,
  mapper: BlogImgMapper,
  furiganaOn = false,
): string {
  const parts: string[] = [];
  let imgIdx = 0;

  for (const blk of blocks) {
    if (blk && blk.type === "img") {
      const src = mapper.resolveSlot(imgIdx, blk.src || "");
      imgIdx += 1;
      if (src) parts.push(buildBlogImgTag(src));
      continue;
    }
    const jpRaw = String(blk?.jp || "");
    const jpHtml = furiganaOn
      ? sanitizeFuriganaSnippet(jpRaw)
      : escapeHtml(jpRaw).replace(/\r?\n/g, "<br>");
    const zhRaw = String(blk?.zh || "").trim();
    const zhHtml = zhRaw ? escapeHtml(zhRaw).replace(/\r?\n/g, "<br>") : "";

    if (mode === "zh-only") {
      if (zhHtml) parts.push(`<div>${zhHtml}</div>`);
      else if (jpHtml) parts.push(`<em>${jpHtml}</em>`);
    } else if (mode === "zh-ja") {
      if (zhHtml) parts.push(`<div>${zhHtml}</div><em>${jpHtml}</em>`);
      else if (jpHtml) parts.push(`<em>${jpHtml}</em>`);
    } else {
      if (zhHtml) parts.push(`<em>${jpHtml}</em><div>${zhHtml}</div>`);
      else if (jpHtml) parts.push(`<em>${jpHtml}</em>`);
    }
  }

  for (const extra of mapper.getUnplacedImgs()) {
    parts.push(buildBlogImgTag(extra));
  }
  return parts.filter(Boolean).join("");
}

export function rewriteTranslatedHtmlImages(rawHtml: string, mapper: BlogImgMapper): string {
  const raw = String(rawHtml || "");
  if (!raw) return "";

  let input = raw;
  if (!/<img\b/i.test(input) && /【图片\d+】/.test(input)) {
    input = replacePlaceholderImgs(input, mapper);
  }
  const hasBlockOrBr = /<(?:br|p|div)\b/i.test(input);
  const normalized = hasBlockOrBr ? input : input.replace(/\r?\n/g, "<br>");

  if (typeof DOMParser === "undefined" || typeof Node === "undefined") {
    return normalized;
  }

  const ALLOWED = new Set([
    "EM",
    "SPAN",
    "BR",
    "P",
    "DIV",
    "B",
    "STRONG",
    "I",
    "U",
    "RUBY",
    "RT",
    "RP",
    "IMG",
    "A",
    "HR",
  ]);
  const doc = new DOMParser().parseFromString(normalized, "text/html");
  let imgSlot = 0;

  const walk = (node: Node): string => {
    if (node.nodeType === Node.TEXT_NODE) {
      return escapeHtml(node.textContent || "");
    }
    if (node.nodeType !== Node.ELEMENT_NODE) return "";
    const el = node as Element;
    const tag = el.tagName.toUpperCase();
    if (tag === "SCRIPT" || tag === "STYLE" || tag === "NOSCRIPT") return "";
    if (tag === "BR" || tag === "HR") return `<${tag.toLowerCase()}>`;
    if (tag === "IMG") {
      const src = mapper.resolveSlot(imgSlot, el.getAttribute("src") || "");
      imgSlot += 1;
      return src ? buildBlogImgTag(src) : "";
    }
    const inner = Array.from(el.childNodes).map(walk).join("");
    if (!ALLOWED.has(tag)) return inner;
    if (tag === "A") {
      const hasImgChild = Boolean(el.querySelector("img"));
      const visibleText = (el.textContent || "").replace(/\s+/g, "");
      if (hasImgChild && !visibleText) return inner;
      const href = String(el.getAttribute("href") || "").trim();
      if (!/^https?:\/\//i.test(href)) return inner;
      return `<a href="${escapeHtml(href)}" target="_blank" rel="noopener noreferrer" class="underline text-[var(--skin-accent)] break-all">${inner}</a>`;
    }
    return `<${tag.toLowerCase()}>${inner}</${tag.toLowerCase()}>`;
  };

  return Array.from(doc.body.childNodes).map(walk).join("");
}
