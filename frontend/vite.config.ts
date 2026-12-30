import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv } from "vite";

// In development the Vite dev server proxies /api to the FastAPI backend.
// Override the target with VITE_PROXY_TARGET (env or frontend/.env) when the
// backend runs elsewhere.
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, ".", "");
  const proxyTarget = env.VITE_PROXY_TARGET || "http://127.0.0.1:8000";
  return {
    plugins: [react(), tailwindcss()],
    server: {
      host: "127.0.0.1",
      port: 3000,
      strictPort: true,
      proxy: {
        "/api": { target: proxyTarget, changeOrigin: true },
        // FastAPI docs, so the "API docs" links work from the dev server too.
        "/docs": { target: proxyTarget, changeOrigin: true },
        "/redoc": { target: proxyTarget, changeOrigin: true },
        "/openapi.json": { target: proxyTarget, changeOrigin: true },
      },
    },
    preview: {
      host: "127.0.0.1",
      port: 3000,
      strictPort: true,
    },
    build: {
      outDir: "dist",
      sourcemap: false,
    },
  };
});
