import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "");
  // Default 8001: port 8000 is often an old API process without /school/themes.
  const target = env.VITE_API_TARGET || "http://127.0.0.1:8001";

  return {
    plugins: [react()],
    resolve: { alias: { "@": new URL("./src", import.meta.url).pathname } },
    server: {
      port: Number(env.VITE_DEV_PORT) || 5173,
      strictPort: false,
      host: true,
      proxy: { "/api": target, "/files": target },
    },
  };
});