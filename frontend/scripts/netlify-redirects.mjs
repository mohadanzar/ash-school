/**
 * After `vite build`, write Netlify _redirects so /api and /files proxy to your live backend.
 * Set NETLIFY_API_ORIGIN in Netlify (e.g. https://school-erp-api.onrender.com).
 * Leave VITE_API_ORIGIN unset when using this proxy (browser stays same-origin).
 */
import { writeFileSync, existsSync } from "fs";
import { join, dirname } from "path";
import { fileURLToPath } from "url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const dist = join(root, "dist");
const api = (process.env.NETLIFY_API_ORIGIN || process.env.VITE_API_ORIGIN || "").replace(/\/$/, "");

if (!existsSync(dist)) {
  console.error("dist/ not found — run vite build first");
  process.exit(1);
}

let rules = "/*    /index.html   200\n";
if (api) {
  rules =
    `/api/*    ${api}/api/:splat    200\n` +
    `/files/*    ${api}/files/:splat    200\n` +
    rules;
  console.log(`Wrote Netlify proxy redirects → ${api}`);
} else {
  console.warn("NETLIFY_API_ORIGIN not set: no API proxy. Set VITE_API_ORIGIN + CORS on the backend instead.");
}

writeFileSync(join(dist, "_redirects"), rules, "utf8");