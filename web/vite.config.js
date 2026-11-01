import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      "/chat": {
        target: "http://127.0.0.1:8000",
        timeout: 0,
        proxyTimeout: 0,
      },
      "/health": "http://127.0.0.1:8000",
    },
  },
});
