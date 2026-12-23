import { useMemo, useState } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { PageHeader } from "@/components/ui";
import { Loading, useGet } from "@/components/kit";
import { dayKey, fmtDateTime, parseLocal } from "./lib";

interface CalItem { type: string; id: string; title: string; start: string; end: string | null; all_day: boolean; event_type?: string; location?: string | null }
const COLORS: Record<string, string> = {
  holiday: "bg-red-100 text-red-800", event: "bg-brand-100 text-brand-900", exam: "bg-amber-500/20 text-amber-900",
  activity: "bg-sky-100 text-sky-900", meeting: "bg-violet-100 text-violet-900",
};
const LABELS: Record<string, string> = { holiday: "Holiday", event: "Event", exam: "Exam", activity: "Activity", meeting: "Meeting" };
const iso = (d: Date) => dayKey(d);

export default function CalendarPage() {
  const [cursor, setCursor] = useState(() => { const d = new Date(); return new Date(d.getFullYear(), d.getMonth(), 1); });
  const [selected, setSelected] = useState<string | null>(null);
  const first = cursor;
  const last = new Date(cursor.getFullYear(), cursor.getMonth() + 1, 0);
  const q = useGet<{ items: CalItem[] }>(["calendar", iso(first)], "/calendar", { from: iso(first), to: iso(last) });

  const byDay = useMemo(() => {
    const m: Record<string, CalItem[]> = {};
    for (const it of q.data?.items ?? []) {
      const s = parseLocal(it.start);
      const e = it.end ? parseLocal(it.end) : s;
      for (let d = new Date(s.getFullYear(), s.getMonth(), s.getDate()); d <= e && d <= last; d.setDate(d.getDate() + 1)) {
        if (d >= first) (m[dayKey(d)] ??= []).push(it);
      }
    }
    return m;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [q.data, cursor]);

  const lead = (first.getDay() + 6) % 7; // Monday first
  const cells: (Date | null)[] = [...Array(lead).fill(null), ...Array.from({ length: last.getDate() }, (_, i) => new Date(cursor.getFullYear(), cursor.getMonth(), i + 1))];
  while (cells.length % 7) cells.push(null);
  const todayKey = dayKey(new Date());
  const shown = selected ? (byDay[selected] ?? []) : (q.data?.items ?? []);

  return (
    <>
      <PageHeader title="School calendar" subtitle="Holidays, events, exams, activities and your meetings" />
      <div className="mb-3 flex items-center gap-2">
        <button className="btn-ghost !px-2" aria-label="Previous month" onClick={() => { setSelected(null); setCursor(new Date(cursor.getFullYear(), cursor.getMonth() - 1, 1)); }}><ChevronLeft className="h-4 w-4" /></button>
        <h2 className="min-w-40 text-center font-display text-lg text-brand-900">{cursor.toLocaleDateString("en-IN", { month: "long", year: "numeric" })}</h2>
        <button className="btn-ghost !px-2" aria-label="Next month" onClick={() => { setSelected(null); setCursor(new Date(cursor.getFullYear(), cursor.getMonth() + 1, 1)); }}><ChevronRight className="h-4 w-4" /></button>
        <button className="btn-ghost" onClick={() => { const d = new Date(); setSelected(null); setCursor(new Date(d.getFullYear(), d.getMonth(), 1)); }}>Today</button>
      </div>
      <div className="mb-3 flex flex-wrap gap-2 text-xs">{Object.keys(LABELS).map((k) => <span key={k} className={`rounded-full px-2 py-0.5 ${COLORS[k]}`}>{LABELS[k]}</span>)}</div>
      <Loading q={q}>{() => (
        <div className="grid gap-4 lg:grid-cols-[1fr_340px]">
          <div className="card overflow-x-auto !p-2">
            <div className="grid min-w-[560px] grid-cols-7 gap-px text-xs">
              {["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((d) => <div key={d} className="px-2 py-1 font-medium text-ink-soft">{d}</div>)}
              {cells.map((d, i) => {
                if (!d) return <div key={i} className="min-h-20 bg-black/[0.02]" />;
                const k = dayKey(d);
                const items = byDay[k] ?? [];
                return (
                  <button key={i} onClick={() => setSelected(selected === k ? null : k)}
                    className={`min-h-20 border p-1 text-left align-top hover:bg-brand-50 ${selected === k ? "border-brand-600" : "border-black/5"}`}>
                    <div className={`mb-1 text-xs ${k === todayKey ? "inline-flex h-5 w-5 items-center justify-center rounded-full bg-brand-600 text-white" : "text-ink-soft"}`}>{d.getDate()}</div>
                    {items.slice(0, 2).map((it) => <div key={it.type + it.id} className={`mb-0.5 truncate rounded px-1 ${COLORS[it.type] ?? ""}`}>{it.title}</div>)}
                    {items.length > 2 && <div className="text-ink-faint">+{items.length - 2} more</div>}
                  </button>
                );
              })}
            </div>
          </div>
          <div className="card">
            <h3 className="mb-2 text-sm font-semibold">{selected ? new Date(`${selected}T00:00:00`).toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long" }) : "This month"}</h3>
            {shown.length === 0 ? <p className="text-sm text-ink-faint">Nothing scheduled.</p> : (
              <ul className="space-y-2">
                {shown.map((it) => (
                  <li key={it.type + it.id} className="text-sm">
                    <span className={`mr-2 rounded-full px-2 py-0.5 text-xs ${COLORS[it.type] ?? ""}`}>{LABELS[it.type] ?? it.type}</span>{it.title}
                    <div className="text-xs text-ink-faint">
                      {it.all_day ? `${parseLocal(it.start).toLocaleDateString("en-IN", { day: "numeric", month: "short" })}${it.end && it.end !== it.start ? ` to ${parseLocal(it.end).toLocaleDateString("en-IN", { day: "numeric", month: "short" })}` : ""}` : fmtDateTime(it.start)}
                      {it.location ? ` · ${it.location}` : ""}
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      )}</Loading>
    </>
  );
}
