/** Backend origin for production (Netlify + API on Render/Railway). Empty = same host (dev proxy). */
export function apiOrigin(): string {
  return (import.meta.env.VITE_API_ORIGIN as string | undefined)?.replace(/\/$/, "") ?? "";
}

export function apiV1Base(): string {
  const origin = apiOrigin();
  return origin ? `${origin}/api/v1` : "/api/v1";
}

/** Absolute URL for API or /files paths (or relative when using Netlify proxy). */
export function siteUrl(path: string): string {
  if (/^https?:\/\//i.test(path)) return path;
  const origin = apiOrigin();
  const p = path.startsWith("/") ? path : `/${path}`;
  return origin ? `${origin}${p}` : p;
}