import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { writeFileSync } from "node:fs";

// With VITE_BUILD_ID set (the Docker build), the same id the bundle carries is
// written beside it for the server to send as X-Reliafy-Build.
const buildIdFile = () => ({
  name: "reliafy-build-id",
  apply: "build",
  closeBundle() {
    if (process.env.VITE_BUILD_ID) writeFileSync("dist/build-id.txt", process.env.VITE_BUILD_ID);
  },
});

// Self-hosted builds (single-user, or local accounts) load nothing from third
// parties: the Google Fonts links in index.html go, and the app imports the
// same fonts from its own bundle (src/fontsLocal.js).
const selfHosted =
  String(process.env.VITE_AUTH_DISABLED || "").toLowerCase() === "true" ||
  String(process.env.VITE_AUTH_MODE || "").toLowerCase() === "local";
export const GOOGLE_FONT_LINKS = /\s*<link[^>]+(fonts\.googleapis\.com|fonts\.gstatic\.com)[^>]*\/>/g;
const noThirdPartyFonts = () => ({
  name: "reliafy-local-fonts",
  transformIndexHtml(html) {
    return selfHosted ? html.replace(GOOGLE_FONT_LINKS, "") : html;
  },
});

// During development the React dev server runs on :5173 and proxies API calls
// to the FastAPI backend on :8000. In production the backend serves the built
// files directly, so everything is one origin / one port.
export default defineConfig({
  plugins: [react(), buildIdFile(), noThirdPartyFonts()],
  build: {
    outDir: "dist",
    rollupOptions: {
      output: {
        // src/api.js and the files under src/api/ stay together in one chunk, loaded with the
        // entry, so a page loaded on demand never fetches its API code file by file. Nothing
        // else is assigned here: every other module is chunked as Rollup decides.
        manualChunks(id) {
          return /\/src\/api(\.js$|\/)/.test(id.split("?")[0]) ? "api" : undefined;
        },
      },
    },
  },
  server: {
    proxy: {
      "/api": "http://localhost:8000",
    },
  },
});
