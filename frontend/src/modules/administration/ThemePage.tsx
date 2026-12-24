import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { loadSchoolThemes, saveSchoolThemes } from "@/lib/schoolThemes";
import {
  DEFAULT_UI_THEMES,
  mergeUiThemes,
  normalizeUiThemes,
  applyRoleTheme,
  applyThemeForUser,
  type RoleTheme,
  type UiThemes,
} from "@/lib/theme";
import { useAuth } from "@/lib/auth";
import { PageHeader, Section } from "@/components/ui";
import { Loading, useAction } from "@/components/kit";
import { FormActions } from "./shared";

const ROLES: { id: keyof UiThemes; label: string; hint: string }[] = [
  { id: "admin", label: "Admin", hint: "Office staff and administrators" },
  { id: "teacher", label: "Teacher", hint: "Teachers and class coordinators" },
  { id: "parent", label: "Parent / student", hint: "Parent portal (student view)" },
];

const FIELDS: { key: keyof RoleTheme; label: string; help: string }[] = [
  { key: "sidebar", label: "Sidebar", help: "Left navigation background" },
  { key: "primary", label: "Primary", help: "Buttons, links and highlights" },
  { key: "accent", label: "Accent", help: "Icons and small accents" },
];

function RoleEditor({
  role,
  theme,
  onChange,
  onPreview,
}: {
  role: keyof UiThemes;
  theme: RoleTheme;
  onChange: (next: RoleTheme) => void;
  onPreview: () => void;
}) {
  const meta = ROLES.find((r) => r.id === role)!;
  return (
    <div className="rounded-xl border border-black/10 bg-white p-5">
      <div className="mb-4 flex flex-wrap items-start justify-between gap-2">
        <div>
          <h3 className="font-display text-lg text-brand-900">{meta.label}</h3>
          <p className="text-xs text-ink-soft">{meta.hint}</p>
        </div>
        <button type="button" className="btn-ghost text-xs" onClick={onPreview}>
          Preview
        </button>
      </div>
      <div
        className="mb-4 flex h-14 overflow-hidden rounded-lg border border-black/10"
        style={{ background: `linear-gradient(90deg, ${theme.sidebar} 30%, ${theme.primary} 70%, ${theme.accent} 100%)` }}
      />
      <div className="grid gap-4 sm:grid-cols-3">
        {FIELDS.map((f) => (
          <label key={f.key} className="block text-sm">
            <span className="label">{f.label}</span>
            <div className="mt-1 flex items-center gap-2">
              <input
                type="color"
                value={theme[f.key]}
                onChange={(e) => onChange({ ...theme, [f.key]: e.target.value })}
                className="h-10 w-12 cursor-pointer rounded border border-black/15 bg-white p-0.5"
              />
              <input
                type="text"
                value={theme[f.key]}
                onChange={(e) => {
                  const v = e.target.value;
                  if (/^#[0-9a-fA-F]{0,6}$/.test(v)) onChange({ ...theme, [f.key]: v });
                }}
                className="input font-mono text-xs uppercase"
                maxLength={7}
              />
            </div>
            <span className="mt-0.5 block text-[11px] text-ink-faint">{f.help}</span>
          </label>
        ))}
      </div>
    </div>
  );
}

export default function ThemePage() {
  const { can, me } = useAuth();
  const q = useQuery({
    queryKey: ["school-themes"],
    queryFn: async () => ({ ui_themes: await loadSchoolThemes(true) }),
  });
  const [themes, setThemes] = useState<UiThemes>(DEFAULT_UI_THEMES);
  const [busy, setBusy] = useState(false);
  const run = useAction();
  const qc = useQueryClient();
  const editable = can("school:update");

  useEffect(() => {
    if (q.data?.ui_themes) setThemes(mergeUiThemes(q.data.ui_themes));
  }, [q.data]);

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    for (const role of ROLES) {
      for (const f of FIELDS) {
        if (!/^#[0-9a-fA-F]{6}$/.test(themes[role.id][f.key])) {
          await run(async () => {
            throw new Error(`Invalid ${f.label} color for ${role.label}`);
          });
          return;
        }
      }
    }
    const payload = normalizeUiThemes(themes);
    setBusy(true);
    let saved: UiThemes | null = null;
    const ok = await run(async () => {
      saved = await saveSchoolThemes(payload);
    }, "Themes saved — teachers and parents will see them on refresh or next login");
    setBusy(false);
    if (ok && saved) {
      setThemes(saved);
      qc.setQueryData(["school-themes"], { ui_themes: saved });
      qc.setQueryData(["school-branding", me?.id ?? "guest"], saved);
      qc.invalidateQueries({ queryKey: ["school-branding"] });
      qc.invalidateQueries({ queryKey: ["school"] });
      if (me) applyThemeForUser(me, saved);
      window.dispatchEvent(new Event("erp:theme-refresh"));
    }
  };

  const reset = () => setThemes(mergeUiThemes(DEFAULT_UI_THEMES));

  return (
    <>
      <PageHeader
        title="Portal themes"
        subtitle="Set colors for admin, teacher and parent portals. Changes apply for everyone when they sign in."
      />
      <Loading q={q}>
        {() => (
          <form onSubmit={save} className="space-y-6">
            <Section title="Color themes">
              <p className="mb-4 text-sm text-ink-soft">
                Pick sidebar, primary and accent colors for each role. Parents see the parent theme when using the student portal.
              </p>
              <div className="space-y-6">
                {ROLES.map((r) => (
                  <RoleEditor
                    key={r.id}
                    role={r.id}
                    theme={themes[r.id]}
                    onChange={(next) => setThemes((s) => ({ ...s, [r.id]: next }))}
                    onPreview={() => applyRoleTheme(themes[r.id])}
                  />
                ))}
              </div>
            </Section>
            {editable ? (
              <div className="flex flex-wrap items-center gap-3">
                <FormActions busy={busy} />
                <button type="button" className="btn-ghost" onClick={reset}>
                  Reset to defaults
                </button>
              </div>
            ) : (
              <p className="text-xs text-ink-faint">You need school update permission to change themes.</p>
            )}
          </form>
        )}
      </Loading>
    </>
  );
}