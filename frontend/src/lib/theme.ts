import type { Me, Persona } from "./types";

export interface RoleTheme {
  sidebar: string;
  primary: string;
  accent: string;
}

export interface UiThemes {
  admin: RoleTheme;
  teacher: RoleTheme;
  parent: RoleTheme;
}

export const DEFAULT_UI_THEMES: UiThemes = {
  admin: { sidebar: "#123d33", primary: "#237a65", accent: "#e8a33d" },
  teacher: { sidebar: "#1e3a5f", primary: "#2563eb", accent: "#38bdf8" },
  parent: { sidebar: "#4a1942", primary: "#9333ea", accent: "#f472b6" },
};

export function normalizeRoleTheme(t: RoleTheme): RoleTheme {
  return {
    sidebar: t.sidebar.toLowerCase(),
    primary: t.primary.toLowerCase(),
    accent: t.accent.toLowerCase(),
  };
}

export function normalizeUiThemes(themes: UiThemes): UiThemes {
  return {
    admin: normalizeRoleTheme(themes.admin),
    teacher: normalizeRoleTheme(themes.teacher),
    parent: normalizeRoleTheme(themes.parent),
  };
}

export function mergeUiThemes(raw?: Partial<UiThemes> | null): UiThemes {
  const out: UiThemes = {
    admin: { ...DEFAULT_UI_THEMES.admin },
    teacher: { ...DEFAULT_UI_THEMES.teacher },
    parent: { ...DEFAULT_UI_THEMES.parent },
  };
  if (!raw) return out;
  (["admin", "teacher", "parent"] as const).forEach((role) => {
    if (raw[role]) out[role] = { ...out[role], ...raw[role] };
  });
  return out;
}

function parseHex(hex: string): [number, number, number] {
  const h = hex.replace("#", "");
  return [parseInt(h.slice(0, 2), 16), parseInt(h.slice(2, 4), 16), parseInt(h.slice(4, 6), 16)];
}

function rgbStr([r, g, b]: [number, number, number]) {
  return `${r} ${g} ${b}`;
}

function clamp(n: number) {
  return Math.max(0, Math.min(255, Math.round(n)));
}

function mix(a: [number, number, number], b: [number, number, number], t: number): [number, number, number] {
  return [clamp(a[0] + (b[0] - a[0]) * t), clamp(a[1] + (b[1] - a[1]) * t), clamp(a[2] + (b[2] - a[2]) * t)];
}

const WHITE: [number, number, number] = [255, 255, 255];
const BLACK: [number, number, number] = [0, 0, 0];

const UI_THEMES_KEY = "erp.ui_themes";

export function persistUiThemes(themes: UiThemes) {
  try {
    localStorage.setItem(UI_THEMES_KEY, JSON.stringify(themes));
  } catch {
    /* private mode */
  }
}

export function readPersistedUiThemes(): UiThemes | null {
  try {
    const raw = localStorage.getItem(UI_THEMES_KEY);
    if (!raw) return null;
    return mergeUiThemes(JSON.parse(raw) as Partial<UiThemes>);
  } catch {
    return null;
  }
}

const THEME_ROLE_KEY = "erp.last_theme_role";

/** Apply the correct portal colors and persist for the next full page load (Chrome refresh). */
export function applyThemeForUser(
  me: Me | null,
  themes?: Partial<UiThemes> | null,
  roleOverride?: keyof UiThemes | null,
) {
  if (!me && !roleOverride) return;
  const merged = mergeUiThemes(themes ?? readPersistedUiThemes() ?? undefined);
  persistUiThemes(merged);
  const role = roleOverride ?? themeKeyForUser(me);
  try {
    localStorage.setItem(THEME_ROLE_KEY, role);
    if (me?.id) localStorage.setItem("erp.last_user_id", me.id);
  } catch {
    /* ignore */
  }
  applyRoleTheme(merged[role]);
}

export function clearPersistedTheme() {
  try {
    localStorage.removeItem(UI_THEMES_KEY);
    localStorage.removeItem(THEME_ROLE_KEY);
    localStorage.removeItem("erp.last_user_id");
  } catch {
    /* ignore */
  }
}

/** Before React mounts — use last role from localStorage (same browser tab refresh in Chrome). */
export function bootstrapPersistedTheme() {
  const themes = readPersistedUiThemes();
  if (!themes) return;
  try {
    const role = localStorage.getItem(THEME_ROLE_KEY) as keyof UiThemes | null;
    if (!role || !themes[role]) return;
    applyRoleTheme(themes[role]);
  } catch {
    /* ignore */
  }
}

export function applyRoleTheme(theme: RoleTheme) {
  const sidebar = parseHex(theme.sidebar);
  const primary = parseHex(theme.primary);
  const accent = parseHex(theme.accent);
  const root = document.documentElement;
  const set = (name: string, rgb: [number, number, number]) => root.style.setProperty(name, rgbStr(rgb));

  set("--brand-900", sidebar);
  set("--brand-700", mix(sidebar, BLACK, 0.15));
  set("--brand-600", primary);
  set("--brand-500", mix(primary, WHITE, 0.12));
  set("--brand-100", mix(primary, WHITE, 0.82));
  set("--brand-50", mix(primary, WHITE, 0.9));
  set("--accent-500", accent);
}

export function personaThemeKey(persona: Persona | null): keyof UiThemes {
  if (persona === "teacher") return "teacher";
  if (persona === "parent") return "parent";
  return "admin";
}

/** Portal theme from account type (teaching staff always use teacher colors). */
export function themeKeyForUser(me: Me | null): keyof UiThemes {
  if (!me) return "admin";
  if (me.user_type === "guardian") return "parent";
  if (me.teacher_id) return "teacher";
  if (me.is_super_admin || me.permissions.includes("dashboard:admin")) return "admin";
  if (me.user_type === "staff") return "teacher";
  return "admin";
}