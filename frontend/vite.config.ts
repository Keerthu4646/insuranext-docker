import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    // Dev: same-origin calls to /api are proxied to the gateway (no CORS, no tokens in URLs).
    proxy: { "/api": { target: process.env.GATEWAY_URL ?? "http://localhost:8080", changeOrigin: true } },
  },
  build: { sourcemap: false },
  test: { environment: "node" },
});
