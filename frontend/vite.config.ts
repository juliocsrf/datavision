import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import path from "path";

// Build sai direto para o static do backend (FastAPI serve em /portal/).
export default defineConfig({
  base: "/portal/",
  plugins: [react()],
  resolve: { alias: { "@": path.resolve(__dirname, "src") } },
  build: {
    outDir: path.resolve(__dirname, "../backend/app/static/portal"),
    emptyOutDir: true,
  },
  server: {
    port: 5273,
    proxy: { "/api": "http://localhost:8300" },
  },
});
