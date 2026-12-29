import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The build goes where the Python service serves it from (atmo3d).
// npm run dev proxies /api to that service on its default port.
export default defineConfig({
  plugins: [react()],
  base: "./",
  build: { outDir: "../packages/core/src/atmo3d/api/static", emptyOutDir: true,
    license: { fileName: "licenses.md" } },
  server: { proxy: { "/api": { target: "http://127.0.0.1:5006", ws: true } } },
});
