import type { Config } from "tailwindcss";

export default {
  content: ["./index.html", "./src/**/*.{vue,ts,tsx}"],
  darkMode: ["class", '[data-theme="dark"]'],
  theme: {
    extend: {
      colors: {
        skin: {
          bg: "var(--skin-bg)",
          surface: "var(--skin-surface)",
          surface2: "var(--skin-surface-2)",
          border: "var(--skin-border)",
          text: "var(--skin-text)",
          muted: "var(--skin-muted)",
          accent: "var(--skin-accent)",
        },
        saka: {
          nogizaka: "#8b5cf6",
          sakurazaka: "#e879a9",
          hinatazaka: "#38bdf8",
        },
      },
      borderRadius: {
        skin: "var(--skin-radius)",
        "skin-sm": "var(--skin-radius-sm)",
      },
    },
  },
  plugins: [],
} satisfies Config;
