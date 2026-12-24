/**
 * Proxies /api/* and /files/* to NETLIFY_API_ORIGIN at request time (no rebuild needed when you change the URL).
 */
function apiOrigin() {
  const raw =
    (typeof Netlify !== "undefined" && Netlify.env && Netlify.env.get("NETLIFY_API_ORIGIN")) ||
    (typeof Netlify !== "undefined" && Netlify.env && Netlify.env.get("VITE_API_ORIGIN")) ||
    Deno.env.get("NETLIFY_API_ORIGIN") ||
    Deno.env.get("VITE_API_ORIGIN") ||
    "";
  return String(raw).replace(/\/$/, "");
}

export default async function handler(request) {
  const origin = apiOrigin();
  if (!origin) {
    return Response.json(
      {
        detail:
          "API not configured. In Netlify → Site configuration → Environment variables, set NETLIFY_API_ORIGIN to your live API URL (e.g. https://your-api.onrender.com), then trigger a new deploy.",
      },
      { status: 503, headers: { "Content-Type": "application/json" } },
    );
  }

  const inUrl = new URL(request.url);
  const outUrl = `${origin}${inUrl.pathname}${inUrl.search}`;
  const headers = new Headers(request.headers);
  headers.delete("host");

  const init = { method: request.method, headers, redirect: "manual" };
  if (request.method !== "GET" && request.method !== "HEAD") {
    init.body = request.body;
  }

  return fetch(outUrl, init);
}

export const config = { path: ["/api/*", "/files/*"] };