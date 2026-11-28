import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// dev: npm run dev (proxy /api -> backend on :8000); prod: npm run build -> dist/ served by the backend
export default defineConfig({
  plugins: [react()],
  server: { proxy: { "/api": "http://localhost:8000" } },
});
