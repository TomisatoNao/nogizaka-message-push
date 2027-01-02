import { fileURLToPath, URL } from "node:url";
import { defineConfig, type Plugin } from "vite";
import vue from "@vitejs/plugin-vue";

function prototypeMediaPlugin(): Plugin {
  const palette: Record<string, [string, string, string, string]> = {
    nogizaka: ["#f3ecf9", "#cbb4e3", "#6c46a8", "乃木坂46"],
    sakurazaka: ["#fceef4", "#f0bdd0", "#c94e82", "櫻坂46"],
    hinatazaka: ["#eaf5fc", "#b4dcf2", "#1d87c4", "日向坂46"],
  };
  const specs: Record<string, { g: string; t: string; s: string; w: number; h: number }> = {
    "p-1": { g: "nogizaka", t: "冬の光", s: "冨里 奈央", w: 600, h: 800 },
    "p-2": { g: "sakurazaka", t: "東京ドーム", s: "山下 瞳月", w: 600, h: 840 },
    "p-3": { g: "hinatazaka", t: "海辺の散歩", s: "正源司 陽子", w: 640, h: 480 },
    "p-4": { g: "nogizaka", t: "アトリエ", s: "井上 和", w: 600, h: 600 },
    "p-5": { g: "sakurazaka", t: "楽屋", s: "森田 ひかる", w: 600, h: 760 },
    "p-6": { g: "hinatazaka", t: "雪の記憶", s: "小坂 菜緒", w: 640, h: 800 },
    "p-7": { g: "nogizaka", t: "カフェ", s: "遠藤 さくら", w: 800, h: 520 },
    "p-8": { g: "sakurazaka", t: "リハーサル", s: "山下 瞳月", w: 640, h: 640 },
    "p-9": { g: "hinatazaka", t: "夕暮れ", s: "正源司 陽子", w: 600, h: 820 },
    "p-10": { g: "nogizaka", t: "年末", s: "冨里 奈央", w: 600, h: 780 },
    "p-11": { g: "sakurazaka", t: "冬灯", s: "森田 ひかる", w: 720, h: 540 },
    "p-12": { g: "hinatazaka", t: "読書", s: "小坂 菜緒", w: 600, h: 600 },
  };
  return {
    name: "sakamichi-prototype-media",
    apply: "serve",
    configureServer(server) {
      server.middlewares.use((req, res, next) => {
        const raw = req.url || "";
        if (
          raw.startsWith("/api/archive/media/proto/") ||
          raw.startsWith("/api/archive/blog_media/proto/")
        ) {
          const hit = raw.match(/(p-\d+)/);
          const item = specs[hit?.[1] ?? "p-1"] ?? specs["p-1"];
          const [c1, c2, c3, label] = palette[item.g] ?? palette.nogizaka;
          const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${item.w}" height="${item.h}" viewBox="0 0 ${item.w} ${item.h}">
<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="${c1}"/><stop offset="55%" stop-color="${c2}"/><stop offset="100%" stop-color="${c3}" stop-opacity="0.86"/></linearGradient></defs>
<rect width="${item.w}" height="${item.h}" fill="url(#g)"/>
<circle cx="${Math.round(item.w * 0.72)}" cy="${Math.round(item.h * 0.25)}" r="${Math.round(Math.min(item.w, item.h) * 0.23)}" fill="#fff" fill-opacity="0.24"/>
<path d="M0 ${Math.round(item.h * 0.82)} Q${Math.round(item.w * 0.5)} ${Math.round(item.h * 0.6)} ${item.w} ${Math.round(item.h * 0.82)} V${item.h} H0Z" fill="#fff" fill-opacity="0.16"/>
<text x="${Math.round(item.w * 0.08)}" y="${Math.round(item.h * 0.83)}" font-family="PingFang SC,Noto Sans SC,sans-serif" font-size="${Math.round(Math.min(item.w, item.h) * 0.09)}" font-weight="700" fill="rgba(255,255,255,0.96)">${item.t}</text>
<text x="${Math.round(item.w * 0.08)}" y="${Math.round(item.h * 0.9)}" font-family="PingFang SC,Noto Sans SC,sans-serif" font-size="${Math.round(Math.min(item.w, item.h) * 0.044)}" font-weight="500" fill="rgba(255,255,255,0.85)">${item.s} · ${label}</text>
</svg>`;
          res.statusCode = 200;
          res.setHeader("Content-Type", "image/svg+xml; charset=utf-8");
          res.setHeader("Cache-Control", "public, max-age=300");
          res.end(svg);
          return;
        }
        next();
      });
    },
  };
}

export default defineConfig({
  base: "/",
  plugins: [vue(), prototypeMediaPlugin()],
  resolve: {
    alias: {
      "@": fileURLToPath(new URL("./src", import.meta.url)),
    },
  },
  server: {
    host: "127.0.0.1",
    port: 5173,
    proxy: {
      "/api": {
        target: "http://127.0.0.1:46046",
        changeOrigin: true,
      },
      "/static": {
        target: "http://127.0.0.1:46046",
        changeOrigin: true,
      },
    },
  },
  build: {
    outDir: "../src/webui_static/dist",
    emptyOutDir: true,
    sourcemap: false,
  },
  test: {
    environment: "happy-dom",
    globals: true,
  },
});
