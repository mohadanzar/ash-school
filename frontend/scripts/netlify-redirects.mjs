/**
 * Writes Netlify _redirects: proxy /api and /files to NETLIFY_API_ORIGIN, then SPA fallback.
 * Also used before vite build (--pre) into public/_redirects (copied into dist).
 *
 * Edge function api-proxy is the primary proxy (runtime env). _redirects use 200! force
 * as a fallback and for local `netlify dev`.
 */
import { writeFileSync, existsSync, mkdirSync } from "fs";
import { join, dirname } from "path";
import { fileURLToPath } from "url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const pre = process.argv.includes("--pre");
const dist = join(root, "dist");
const outDir = pre ? join(root, "public") : dist;
const outFile = join(outDir, "_redirects");

const onNetlify = process.env.NETLIFY === "true";
const api = (process.env.NETLIFY_API_ORIGIN || process.env.VITE_API_ORIGIN || "").replace(/\/$/, "");
const directApi = Boolean(process.env.VITE_API_ORIGIN?.trim());

if (!pre && !existsSync(dist)) {
  console.error("dist/ not found — run vite build first");
  process.exit(1);
}

if (onNetlify && !api && !directApi && !pre) {
  console.warn(`
WARNING: NETLIFY_API_ORIGIN is not set. Login and API calls will fail until you:

  1) Deploy the API (Render → Blueprint → render.yaml in this repo)
  2) In Netlify → Environment variables → NETLIFY_API_ORIGIN = https://YOUR-API.onrender.com
  3) On the API: CORS_ORIGINS and FRONTEND_URL = https://YOUR-SITE.netlify.app
  4) Trigger a new deploy

See docs/NETLIFY.md
`);
}

mkdirSync(outDir, { recursive: true });

// SPA last; proxy rules must use 200! or Netlify returns 404 for POST /api/...
let rules = "";
if (api && !directApi) {
  rules += `/api/*  ${api}/api/:splat  200!\n`;
  rules += `/files/*  ${api}/files/:splat  200!\n`;
  console.log(pre ? `Pre-build _redirects → ${api}` : `Wrote dist/_redirects proxy → ${api}`);
} else if (!pre) {
  console.warn(
    directApi
      ? "VITE_API_ORIGIN set: browser calls API directly (ensure CORS on backend)."
      : "No NETLIFY_API_ORIGIN at build time: relying on Edge proxy + runtime env.",
  );
}
rules += "/*  /index.html  200\n";

writeFileSync(outFile, rules, "utf8");