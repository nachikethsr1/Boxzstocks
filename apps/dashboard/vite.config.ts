import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Bind to 0.0.0.0 and allow any host so the dev/preview server works behind
// proxies (e.g. sandboxed live previews). The app calls the relative /api
// path, which Vite proxies to the STOCKMIND market-data REST service
// (python3 -m data.rest_api, default port 8787) — the same backend the MCP
// server reads. Browsers never need to know the backend port.
const marketDataProxy = {
  "/api": {
    target: "http://localhost:8787",
    changeOrigin: true,
  },
};

export default defineConfig({
  plugins: [react()],
  server: {
    host: "0.0.0.0",
    port: 5173,
    allowedHosts: true,
    proxy: marketDataProxy,
  },
  preview: {
    host: "0.0.0.0",
    port: 4173,
    allowedHosts: true,
    proxy: marketDataProxy,
  },
});
