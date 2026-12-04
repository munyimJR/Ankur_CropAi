import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { fileURLToPath, URL } from "node:url";

const backendTarget = process.env.BACKEND_URL || "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  build: {
    rollupOptions: {
      output: {
        // Stable vendor chunks: the charting library is only needed by two screens, so it must
        // not ride along with the first page, and app code changes do not bust the vendor cache.
        manualChunks(id) {
          if (!id.includes("node_modules")) return undefined;
          // Libraries used by both the app shell and the charts go in their own chunk. Left
          // unassigned, Rollup folds them into "charts" and the first page would download it.
          if (/[\/](clsx|tailwind-merge|class-variance-authority)[\/]/.test(id)) return "ui-utils";
          if (/[\/](recharts|d3-[^\/]+|victory-vendor|decimal\.js-light|internmap)[\/]/.test(id)) return "charts";
          if (/[\/](motion|framer-motion|motion-dom|motion-utils)[\/]/.test(id)) return "motion";
          if (/[\/](react-router|react-router-dom)[\/]/.test(id)) return "router";
          if (/[\/](react|react-dom|scheduler)[\/]/.test(id)) return "react";
          return undefined;
        },
      },
    },
  },
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  server: {
    host: "127.0.0.1",
    port: 5173,
    proxy: {
      "/api": {
        target: backendTarget,
        changeOrigin: true,
        // When the backend is not running, answer like a real gateway (503 + JSON) instead of a
        // bare 500, so the app can tell "server unreachable" from "server bug" in development
        // exactly as it does behind a production proxy.
        configure: (proxy) => {
          proxy.on("error", (_err, _req, res) => {
            if ("writeHead" in res && !res.headersSent) {
              res.writeHead(503, { "Content-Type": "application/json" });
              res.end(JSON.stringify({ detail: "Backend unreachable" }));
            }
          });
        },
      },
    },
  },
});
