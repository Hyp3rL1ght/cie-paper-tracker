import { defineConfig } from "vite";
import tailwind from "@tailwindcss/vite";
export default defineConfig({
  plugins: [tailwind()],
  // Keep the root Compose .env and production backend out of development.
  envDir: false,
  server: { proxy: { "/api": { target: "http://127.0.0.1:8081" } } },
  esbuild: { jsx: "automatic" },
  build: {
    rollupOptions: { output: { manualChunks: { charts: ["recharts"] } } },
  },
});
