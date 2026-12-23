import { fileURLToPath } from "node:url";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const server = process.env.VOICEE_URL ?? "http://127.0.0.1:8880";
// Rewriting Origin keeps the server's same-site check working through the dev proxy.
const proxy = { target: server, changeOrigin: true, headers: { origin: server }, ws: true };

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  server: { proxy: { "/v1": proxy, "/health": proxy, "/docs": proxy, "/openapi.json": proxy } },
});
