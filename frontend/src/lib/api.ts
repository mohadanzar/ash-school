import axios, { AxiosError, InternalAxiosRequestConfig } from "axios";
import { apiV1Base, siteUrl } from "./apiBase";

const ACCESS = "erp.access";
const REFRESH = "erp.refresh";

export const tokens = {
  get access() { try { return localStorage.getItem(ACCESS); } catch { return null; } },
  get refresh() { try { return localStorage.getItem(REFRESH); } catch { return null; } },
  set(access: string, refresh: string) { try { localStorage.setItem(ACCESS, access); localStorage.setItem(REFRESH, refresh); } catch { /* storage blocked */ } },
  clear() { try { localStorage.removeItem(ACCESS); localStorage.removeItem(REFRESH); } catch { /* ignore */ } },
};

export const api = axios.create({ baseURL: apiV1Base() });

api.interceptors.request.use((cfg) => {
  const t = tokens.access;
  if (t) cfg.headers.Authorization = `Bearer ${t}`;
  return cfg;
});

let refreshing: Promise<string | null> | null = null;

async function doRefresh(): Promise<string | null> {
  const rt = tokens.refresh;
  if (!rt) return null;
  try {
    const { data } = await axios.post(siteUrl("/api/v1/auth/refresh"), { refresh_token: rt });
    tokens.set(data.access_token, data.refresh_token);
    return data.access_token as string;
  } catch {
    tokens.clear();
    return null;
  }
}

api.interceptors.response.use(
  (r) => r,
  async (err: AxiosError) => {
    const cfg = err.config as (InternalAxiosRequestConfig & { _retried?: boolean }) | undefined;
    const isAuthCall = cfg?.url?.startsWith("/auth/");
    if (err.response?.status === 401 && cfg && !cfg._retried && !isAuthCall) {
      cfg._retried = true;
      refreshing ??= doRefresh().finally(() => { refreshing = null; });
      const fresh = await refreshing;
      if (fresh) {
        cfg.headers.Authorization = `Bearer ${fresh}`;
        return api(cfg);
      }
      window.dispatchEvent(new Event("erp:logout"));
    }
    return Promise.reject(err);
  },
);

/** Human-readable message from the backend's error envelope. */
export function errorMessage(e: unknown): string {
  const ae = e as AxiosError<{ error?: { message?: string; details?: unknown } }>;
  const msg = ae.response?.data?.error?.message;
  if (msg) return msg;
  if (ae.response?.status === 429) return "Too many attempts. Please wait a minute and try again.";
  const plainDetail = (ae.response?.data as { detail?: string } | undefined)?.detail;
  if (ae.response?.status === 503 && plainDetail) return plainDetail;
  if (ae.response?.status === 404) {
    if (msg) return msg;
    const path = String(ae.config?.url ?? ae.config?.baseURL ?? "");
    if (path.includes("auth") || path.includes("/api")) {
      return "API not connected. Deploy the backend (e.g. Render), set NETLIFY_API_ORIGIN on Netlify to that API URL, and redeploy.";
    }
    return "Not found.";
  }
  if (ae.code === "ERR_NETWORK") return "Cannot reach the server. Is the backend running?";
  return "Something went wrong. Please try again.";
}
