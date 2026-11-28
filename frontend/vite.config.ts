import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// Vite 8 requiere Node ^20.19.0 o >=22.12.0.
// En desarrollo, /api se redirige al backend FastAPI para evitar CORS.
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "");

  return {
    plugins: [react(), tailwindcss()],
    server: {
      port: 5173,
      proxy: {
        "/api": {
          target: env.VITE_PROXY_TARGET ?? "http://localhost:8003",
          changeOrigin: true,
        },
      },
    },
  };
});
