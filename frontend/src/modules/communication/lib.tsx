import { ReactNode } from "react";
import { useGet } from "@/components/kit";

export interface Grade { id: number; name: string }
export interface SectionRow { id: string; name: string; grade: string; grade_id: number }

export const useGrades = (enabled = true) => useGet<{ items: Grade[] }>(["grades"], "/grades", {}, enabled);
export const useAllSections = (enabled = true) => useGet<{ items: SectionRow[] }>(["sections-all"], "/sections", {}, enabled);
export const sectionLabel = (s: SectionRow) => `${s.grade} ${s.name}`;

/** "YYYY-MM-DDTHH:mm" from a datetime-local input -> ISO string (or null when blank). */
export const toIso = (v: string): string | null => (v ? new Date(v).toISOString() : null);

const pad = (n: number) => String(n).padStart(2, "0");
/** ISO string -> value for a datetime-local input. */
export function toLocalInput(s?: string | null): string {
  if (!s) return "";
  const d = new Date(s);
  if (isNaN(d.getTime())) return "";
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

/** Parse either a date-only string (local midnight) or a datetime string. */
export function parseLocal(s: string): Date {
  return s.length <= 10 ? new Date(`${s}T00:00:00`) : new Date(s);
}
export const dayKey = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
export const fmtDateTime = (s?: string | null) =>
  s ? new Date(s).toLocaleString("en-IN", { day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit" }) : "–";

export function CheckList({ label, items, selected, onChange, empty = "Nothing to choose from." }: {
  label: string; items: { value: string; label: string }[]; selected: string[]; onChange: (v: string[]) => void; empty?: string;
}): ReactNode {
  const toggle = (v: string) => onChange(selected.includes(v) ? selected.filter((x) => x !== v) : [...selected, v]);
  return (
    <div>
      <label className="label">{label}</label>
      {items.length === 0 ? <p className="text-xs text-ink-faint">{empty}</p> : (
        <div className="grid max-h-44 grid-cols-2 gap-1 overflow-y-auto rounded-lg border border-black/10 p-2">
          {items.map((i) => (
            <label key={i.value} className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={selected.includes(i.value)} onChange={() => toggle(i.value)} /> {i.label}
            </label>
          ))}
        </div>
      )}
    </div>
  );
}
