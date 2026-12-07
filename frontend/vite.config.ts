import react from "@vitejs/plugin-react";
import { defineConfig, type Plugin } from "vite";

// Recharts falls back to a blue (#3182bd) for legend entries without a colour. Every series here
// sets its own colour, but the fallback is swapped for copper too, so no blue can ever render
// (PRD 10: no blue, indigo, violet or purple anywhere).
function noBlueFallback(): Plugin {
  return {
    name: "lotlens-no-blue-fallback",
    transform(code, id) {
      if (id.includes("recharts") && code.includes("#3182bd")) return { code: code.split("#3182bd").join("#B5652B"), map: null };
      return null;
    },
  };
}

// Dev server proxies /api to FastAPI on :8000. In production FastAPI serves the built files.
// The 3D scene and the charts are lazy imports, so Rollup splits three.js and Recharts into
// their own chunks; they load after first paint (PRD 10.2).
export default defineConfig({
  plugins: [react(), noBlueFallback()],
  server: {
    port: 5173,
    proxy: { "/api": "http://127.0.0.1:8000", "/hero-photos": "http://127.0.0.1:8000" },
  },
  build: { chunkSizeWarningLimit: 1200 },
  test: { environment: "node", include: ["src/**/*.test.ts"] },
});
