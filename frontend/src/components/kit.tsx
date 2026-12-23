import { ReactNode, useEffect, useState, createContext, useContext, useCallback } from "react";
import clsx from "clsx";
import { X, ChevronLeft, ChevronRight } from "lucide-react";
import { useQuery, keepPreviousData } from "@tanstack/react-query";
import { api, errorMessage } from "@/lib/api";
import { Empty, ErrorBox, Spinner } from "./ui";

/* ---------- Modal ---------- */
export function Modal({ title, open, onClose, children, wide }: { title: string; open: boolean; onClose: () => void; children: ReactNode; wide?: boolean }) {
  useEffect(() => {
    if (!open) return;
    const h = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-black/40 p-4" onMouseDown={onClose}>
      <div className={clsx("mt-10 w-full rounded-xl bg-white p-6 shadow-xl", wide ? "max-w-3xl" : "max-w-lg")} onMouseDown={(e) => e.stopPropagation()} role="dialog" aria-label={title}>
        <div className="mb-4 flex items-center justify-between">
          <h2 className="font-display text-lg text-brand-900">{title}</h2>
          <button onClick={onClose} className="btn-ghost !px-2 !py-1" aria-label="Close"><X className="h-4 w-4" /></button>
        </div>
        {children}
      </div>
    </div>
  );
}

/* ---------- Toasts ---------- */
const ToastCtx = createContext<(msg: string, kind?: "ok" | "err") => void>(() => {});
export const useToast = () => useContext(ToastCtx);
export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<{ id: number; msg: string; kind: "ok" | "err" }[]>([]);
  const push = useCallback((msg: string, kind: "ok" | "err" = "ok") => {
    const id = Date.now() + Math.random();
    setItems((s) => [...s, { id, msg, kind }]);
    setTimeout(() => setItems((s) => s.filter((i) => i.id !== id)), 4000);
  }, []);
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="fixed bottom-4 right-4 z-[60] space-y-2">
        {items.map((i) => (
          <div key={i.id} className={clsx("rounded-lg px-4 py-2 text-sm text-white shadow-lg", i.kind === "ok" ? "bg-brand-700" : "bg-red-600")}>{i.msg}</div>
        ))}
      </div>
    </ToastCtx.Provider>
  );
}

/** Helper: run a mutation-style async action with toast feedback. Returns true on success. */
export function useAction() {
  const toast = useToast();
  return useCallback(async (fn: () => Promise<unknown>, okMsg = "Saved") => {
    try { await fn(); toast(okMsg); return true; } catch (e) { toast(errorMessage(e), "err"); return false; }
  }, [toast]);
}

/* ---------- Form fields ---------- */
export function Field({ label, children, hint }: { label: string; children: ReactNode; hint?: string }) {
  return (
    <div>
      <label className="label">{label}</label>
      {children}
      {hint && <p className="mt-1 text-xs text-ink-faint">{hint}</p>}
    </div>
  );
}
export function TextInput({ label, value, onChange, type = "text", required, hint, placeholder }: { label: string; value: string | number | null | undefined; onChange: (v: string) => void; type?: string; required?: boolean; hint?: string; placeholder?: string }) {
  return <Field label={label} hint={hint}><input className="input" type={type} value={value ?? ""} required={required} placeholder={placeholder} onChange={(e) => onChange(e.target.value)} /></Field>;
}
export function TextArea({ label, value, onChange, rows = 3 }: { label: string; value: string | null | undefined; onChange: (v: string) => void; rows?: number }) {
  return <Field label={label}><textarea className="input" rows={rows} value={value ?? ""} onChange={(e) => onChange(e.target.value)} /></Field>;
}
export function SelectInput({ label, value, onChange, options, placeholder = "Select…", required }: { label: string; value: string | null | undefined; onChange: (v: string) => void; options: { value: string; label: string }[]; placeholder?: string; required?: boolean }) {
  return (
    <Field label={label}>
      <select className="input" value={value ?? ""} required={required} onChange={(e) => onChange(e.target.value)}>
        <option value="">{placeholder}</option>
        {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
      </select>
    </Field>
  );
}
export function Checkbox({ label, checked, onChange }: { label: string; checked: boolean; onChange: (v: boolean) => void }) {
  return <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} /> {label}</label>;
}

/* ---------- Badge ---------- */
const tones: Record<string, string> = {
  good: "bg-brand-100 text-brand-900", warn: "bg-amber-500/20 text-amber-900", bad: "bg-red-100 text-red-800", neutral: "bg-black/5 text-ink-soft",
};
const statusTone: Record<string, string> = {
  active: "good", present: "good", paid: "good", published: "good", approved: "good", received: "good", open: "good", completed: "good", sent: "good",
  pending: "warn", partial: "warn", late: "warn", draft: "neutral", scheduled: "warn", requested: "warn", pending_approval: "warn", marks_entry: "warn",
  absent: "bad", overdue: "bad", cancelled: "bad", rejected: "bad", inactive: "neutral", reversed: "bad", void: "bad", alert: "bad", warning: "warn", info: "neutral",
};
export function Badge({ children, tone }: { children: string; tone?: "good" | "warn" | "bad" | "neutral" }) {
  return <span className={clsx("inline-block rounded-full px-2 py-0.5 text-xs font-medium capitalize", tones[tone ?? statusTone[children] ?? "neutral"])}>{children.replace(/_/g, " ")}</span>;
}

/* ---------- Table ---------- */
export interface Column<T> { header: string; cell: (row: T) => ReactNode; className?: string }
export function DataTable<T>({ rows, columns, rowKey, onRowClick, empty = "Nothing to show." }: { rows: T[]; columns: Column<T>[]; rowKey: (r: T) => string; onRowClick?: (r: T) => void; empty?: string }) {
  if (rows.length === 0) return <Empty>{empty}</Empty>;
  return (
    <div className="overflow-x-auto">
      <table className="w-full">
        <thead><tr>{columns.map((c) => <th key={c.header} className="th">{c.header}</th>)}</tr></thead>
        <tbody>
          {rows.map((r) => (
            <tr key={rowKey(r)} onClick={onRowClick ? () => onRowClick(r) : undefined} className={clsx("border-t border-black/5", onRowClick && "cursor-pointer hover:bg-brand-50")}>
              {columns.map((c) => <td key={c.header} className={clsx("td", c.className)}>{c.cell(r)}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Pager({ page, pageSize, total, onPage }: { page: number; pageSize: number; total: number; onPage: (p: number) => void }) {
  const pages = Math.max(1, Math.ceil(total / pageSize));
  if (pages <= 1) return null;
  return (
    <div className="mt-3 flex items-center justify-end gap-2 text-sm text-ink-soft">
      <span>Page {page} of {pages} · {total} total</span>
      <button className="btn-ghost !px-2" disabled={page <= 1} onClick={() => onPage(page - 1)}><ChevronLeft className="h-4 w-4" /></button>
      <button className="btn-ghost !px-2" disabled={page >= pages} onClick={() => onPage(page + 1)}><ChevronRight className="h-4 w-4" /></button>
    </div>
  );
}

/* ---------- Data hooks ---------- */
export interface Paged<T> { items: T[]; total: number; page: number; page_size: number }

/** GET a paginated list. Query params with empty values are dropped. */
export function usePaged<T>(key: string, url: string, params: Record<string, unknown> = {}, enabled = true) {
  const [page, setPage] = useState(1);
  const clean = Object.fromEntries(Object.entries(params).filter(([, v]) => v !== "" && v != null));
  const q = useQuery({
    queryKey: [key, url, clean, page], enabled, placeholderData: keepPreviousData,
    queryFn: async () => (await api.get<Paged<T>>(url, { params: { ...clean, page, page_size: 20 } })).data,
  });
  return { ...q, page, setPage };
}

/** GET any JSON (plain lists, objects). */
export function useGet<T>(key: unknown[], url: string, params: Record<string, unknown> = {}, enabled = true) {
  const clean = Object.fromEntries(Object.entries(params).filter(([, v]) => v !== "" && v != null));
  return useQuery({ queryKey: [...key, url, clean], enabled, queryFn: async () => (await api.get<T>(url, { params: clean })).data });
}

export function Loading<T>({ q, children }: { q: { isLoading: boolean; error: unknown; data: T | undefined }; children: (d: T) => ReactNode }) {
  if (q.isLoading) return <Spinner />;
  if (q.error || q.data === undefined) return <ErrorBox message={errorMessage(q.error)} />;
  return <>{children(q.data)}</>;
}

/* ---------- Tabs ---------- */
export function Tabs({ tabs, value, onChange }: { tabs: { id: string; label: string }[]; value: string; onChange: (id: string) => void }) {
  return (
    <div className="mb-4 flex gap-1 overflow-x-auto border-b border-black/10">
      {tabs.map((t) => (
        <button key={t.id} onClick={() => onChange(t.id)}
          className={clsx("whitespace-nowrap border-b-2 px-4 py-2 text-sm", value === t.id ? "border-brand-600 font-medium text-brand-900" : "border-transparent text-ink-soft hover:text-ink")}>{t.label}</button>
      ))}
    </div>
  );
}

/** Convert API list rows to <select> options. */
export const opts = <T,>(rows: T[] | undefined, value: (r: T) => string, label: (r: T) => string) => (rows ?? []).map((r) => ({ value: value(r), label: label(r) }));

export const fmtDate = (d?: string | null) => (d ? new Date(d).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" }) : "–");
export const today = () => new Date().toISOString().slice(0, 10);
