import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// Dev server proxies the API to a locally running stack (./deploy.sh --host 127.0.0.1).
// The proxy presents the stack's origin so the backend CSRF check (ADR-0006) passes.
const STACK = process.env.PCT_STACK_ORIGIN ?? "https://127.0.0.1";
const proxy = {
  target: STACK,
  secure: false, // self-signed certificate
  changeOrigin: true,
  headers: { Origin: STACK },
};

export default defineConfig({
  plugins: [react()],
  build: {
    sourcemap: false,
    // Hashed assets go to /assets/, which nginx serves as immutable.
    assetsDir: "assets",
    // hls.js (~580 kB) is a lazily loaded chunk used only on the watch page.
    chunkSizeWarningLimit: 700,
  },
  server: {
    proxy: { "/api": proxy, "/media": proxy, "/upload": proxy },
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/test/setup.ts"],
    css: { modules: { classNameStrategy: "non-scoped" } },
  },
});
