import { defineConfig } from "vite";
import tailwind from "@tailwindcss/vite";
export default defineConfig(({ mode }) => ({
  plugins: [tailwind(), {
    name: "android-local-assets",
    apply: (_, env) => env.mode === "android",
    transformIndexHtml: {
      order: "pre",
      handler: html => html.replace('<script src="/appearance.js"></script>', "").replace("<head>", `<head>
    <meta http-equiv="Content-Security-Policy" content="default-src 'self'; connect-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; frame-src 'none'; form-action 'none'; base-uri 'none'"/>`),
    },
  }],
  // Keep the root Compose .env and production backend out of development.
  envDir: false,
  server: { proxy: {
    "/api": { target: "http://127.0.0.1:8081" },
    "/appearance.js": { target: "http://127.0.0.1:8081" },
  } },
  esbuild: { jsx: "automatic" },
  build: {
    ...(mode === "windows-runtime" && {
      outDir: process.env.CIE_WINDOWS_BUILD_DIR,
      license: true,
    }),
    rollupOptions: { output: { manualChunks: { charts: ["recharts"] } } },
  },
}));
