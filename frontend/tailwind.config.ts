import type { Config } from "tailwindcss";

// "Daylight Lot" tokens (PRD 10.1). The default palette is replaced, not extended, so no
// blue, indigo, violet or purple class can exist anywhere in the app.
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    colors: {
      transparent: "transparent",
      current: "currentColor",
      white: "#FFFFFF",
      canvas: "#F4F3EF",
      surface: "#FFFFFF",
      raised: "#FBFAF8",
      ink: { DEFAULT: "#1D1C1A", 2: "#5C5850", 3: "#8C867C" },
      line: "#E4E0D8",
      green: { 50: "#E4F3EA", 500: "#2E8B57", 700: "#1F6F4A" },
      amber: { 50: "#FDF1D8", 500: "#E39B12", 800: "#8A5A00" },
      red: { 50: "#FBE8E5", 600: "#C8372D" },
      copper: "#B5652B",
      olive: "#7A8A3A",
      sand: "#C9B48A",
      asphalt: "#2B2A27",
    },
    fontFamily: {
      display: ['"Space Grotesk"', "system-ui", "sans-serif"],
      sans: ["Inter", "system-ui", "sans-serif"],
    },
    fontSize: {
      xs: ["12px", "16px"], sm: ["14px", "20px"], base: ["16px", "24px"], lg: ["20px", "28px"],
      xl: ["28px", "34px"], "2xl": ["40px", "44px"],
    },
    extend: {
      borderRadius: { card: "14px", tile: "10px" },
      boxShadow: {
        "elev-1": "0 1px 2px rgba(29,28,26,.06), 0 2px 6px rgba(29,28,26,.05)",
        "elev-2": "0 2px 4px rgba(29,28,26,.06), 0 8px 20px rgba(29,28,26,.08), 0 24px 48px -12px rgba(29,28,26,.10)",
        "elev-3": "0 4px 8px rgba(29,28,26,.07), 0 16px 32px rgba(29,28,26,.10), 0 40px 80px -20px rgba(29,28,26,.16)",
        bevel: "inset 0 1px 0 rgba(255,255,255,.9), inset 0 -1px 0 rgba(29,28,26,.05)",
        none: "none",
      },
    },
  },
  plugins: [],
} satisfies Config;
