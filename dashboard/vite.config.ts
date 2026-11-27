import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The Pi has neither Node nor internet: the build is committed under
// klex/api/static and served by FastAPI. CI rebuilds it and fails on a diff.
export default defineConfig({
  plugins: [react()],
  build: {
    outDir: "../klex/api/static",
    emptyOutDir: true,
    sourcemap: false,
    target: "es2022",
  },
  server: {
    proxy: {
      "/api": { target: "http://127.0.0.1:8000", ws: true },
    },
  },
});
