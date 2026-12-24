import { createContext, useCallback, useContext, useEffect, useMemo, useState, ReactNode } from "react";
import { api, tokens } from "./api";
import type { Me, Persona } from "./types";
import { applyThemeForUser, clearPersistedTheme, type UiThemes } from "./theme";

type MeResponse = Me & { ui_themes?: Partial<UiThemes>; theme_role?: keyof UiThemes };

function applyBranding(user: Me, body: { ui_themes?: Partial<UiThemes>; theme_role?: keyof UiThemes }) {
  applyThemeForUser(user, body.ui_themes, body.theme_role ?? null);
}

interface AuthState {
  me: Me | null;
  loading: boolean;
  persona: Persona | null;
  can: (code: string) => boolean;
  login: (identifier: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  reload: () => Promise<void>;
}

const Ctx = createContext<AuthState | null>(null);

export function personaOf(me: Me): Persona {
  if (me.is_super_admin || me.permissions.includes("dashboard:admin")) return "admin";
  if (me.user_type === "guardian") return "parent";
  return "teacher";
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [loading, setLoading] = useState(!!tokens.access);

  const reload = useCallback(async () => {
    try {
      const data = (await api.get<MeResponse>("/me")).data;
      const { ui_themes, theme_role, ...user } = data;
      const profile = { ...(user as Me), theme_role } as Me;
      setMe(profile);
      applyBranding(profile, { ui_themes, theme_role });
    } catch {
      setMe(null);
    }
  }, []);

  useEffect(() => { if (tokens.access) reload().finally(() => setLoading(false)); }, [reload]);
  useEffect(() => {
    const out = () => { tokens.clear(); setMe(null); };
    window.addEventListener("erp:logout", out);
    return () => window.removeEventListener("erp:logout", out);
  }, []);

  const value = useMemo<AuthState>(() => ({
    me, loading,
    persona: me ? personaOf(me) : null,
    can: (code) => !!me && (me.is_super_admin || me.permissions.includes(code)),
    login: async (identifier, password) => {
      const { data } = await api.post<{
        access_token: string;
        refresh_token: string;
        user: MeResponse;
        ui_themes?: Partial<UiThemes>;
        theme_role?: keyof UiThemes;
      }>("/auth/login", { identifier, password });
      tokens.set(data.access_token, data.refresh_token);
      const { ui_themes: _ut, theme_role: _ur, ...user } = data.user;
      const theme_role = data.theme_role ?? _ur;
      const ui_themes = (data.ui_themes ?? _ut) as Partial<UiThemes> | undefined;
      const profile = { ...(user as Me), theme_role } as Me;
      setMe(profile);
      applyBranding(profile, { ui_themes, theme_role });
      window.dispatchEvent(new Event("erp:theme-refresh"));
    },
    logout: async () => {
      const rt = tokens.refresh;
      try { if (rt) await api.post("/auth/logout", { refresh_token: rt }); } catch { /* already invalid */ }
      tokens.clear();
      setMe(null);
      clearPersistedTheme();
      window.dispatchEvent(new Event("erp:theme-refresh"));
    },
    reload,
  }), [me, loading, reload]);

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useAuth() {
  const v = useContext(Ctx);
  if (!v) throw new Error("useAuth outside AuthProvider");
  return v;
}
