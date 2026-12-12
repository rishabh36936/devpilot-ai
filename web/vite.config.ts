import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Deployed on Vercel at the site root. In dev, /api is proxied to the backend.
export default defineConfig({
  plugins: [react()],
  base: "/",
  server: {
    proxy: {
      "/api": { target: process.env.BACKEND_URL ?? "http://localhost:8000", changeOrigin: true },
    },
  },
  build: { outDir: "dist", emptyOutDir: true, sourcemap: false },
});
