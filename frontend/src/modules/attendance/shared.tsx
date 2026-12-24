import { ReactNode, useEffect, useMemo, useState } from "react";
import { api, errorMessage } from "@/lib/api";
import { apiOrigin } from "@/lib/apiBase";
import { useAuth } from "@/lib/auth";
import { useGet } from "@/components/kit";
import { Empty } from "@/components/ui";

export interface Opt { value: string; label: string }

export interface SectionRow { id: string; name: string; grade: string; grade_id: number }
export interface MyClass { section_id: string; section: string; grade_id: number; grade: string; subject_id: string | null; subject: string | null; is_coordinator: boolean }
export interface Child { student_id: string; name: string; admission_number: string; enrollment_id: string | null; class: string | null }
export interface Teacher { id: string; first_name: string; last_name: string; grade_ids: number[] }
export interface Grade { id: number; name: string }
export interface Subject { id: string; name: string }

/** Sections the current staff user can pick: everything for admins, own classes for teachers. */
export function useSectionOptions() {
  const { persona } = useAuth();
  const all = persona === "admin";
  const sections = useGet<{ items: SectionRow[] }>(["sections"], "/sections", {}, all);
  const classes = useGet<{ items: MyClass[] }>(["my-classes"], "/teachers/me/classes", {}, persona === "teacher");
  const options = useMemo<Opt[]>(() => {
    if (all) return (sections.data?.items ?? []).map((s) => ({ value: s.id, label: `${s.grade} ${s.name}` }));
    const seen = new Map<string, string>();
    (classes.data?.items ?? []).forEach((c) => seen.set(c.section_id, `${c.grade} ${c.section}`));
    return [...seen].map(([value, label]) => ({ value, label }));
  }, [all, sections.data, classes.data]);
  const loading = all ? sections.isLoading : classes.isLoading;
  const error = all ? sections.error : classes.error;
  return { options, loading, error, rows: sections.data?.items ?? [], classes: classes.data?.items ?? [] };
}

export function useGrades() {
  const q = useGet<{ items: Grade[] }>(["grades"], "/grades");
  return { ...q, options: (q.data?.items ?? []).map((g) => ({ value: String(g.id), label: g.name })) };
}
export function useSubjects() {
  const { can } = useAuth();
  const q = useGet<{ items: Subject[] }>(["subjects"], "/subjects", {}, can("subjects:read"));
  return { ...q, options: (q.data?.items ?? []).map((s) => ({ value: s.id, label: s.name })) };
}
export function useTeachers(enabled = true) {
  const q = useGet<{ items: Teacher[] }>(["teachers-all"], "/teachers", { page_size: 100 }, enabled);
  return { ...q, items: q.data?.items ?? [], options: (q.data?.items ?? []).map((t) => ({ value: t.id, label: `${t.first_name} ${t.last_name}` })) };
}

export function useChildren(): Child[] {
  const { me } = useAuth();
  return ((me as unknown as { children?: Child[] } | null)?.children) ?? [];
}

/** Child selector state for parent screens; defaults to the first child. */
export function useChild() {
  const children = useChildren();
  const [id, setId] = useState("");
  useEffect(() => { if (!id && children.length) setId(children[0].student_id); }, [children, id]);
  const child = children.find((c) => c.student_id === id) ?? null;
  return { children, child, id, setId };
}

export function ChildPicker({ children, value, onChange }: { children: Child[]; value: string; onChange: (v: string) => void }) {
  if (children.length === 0) return <Empty>No children are linked to your account.</Empty>;
  if (children.length === 1) return <p className="mb-4 text-sm text-ink-soft">{children[0].name} · {children[0].class ?? "Not enrolled"}</p>;
  return (
    <div className="mb-4 max-w-xs">
      <label className="label">Child</label>
      <select className="input" value={value} onChange={(e) => onChange(e.target.value)}>
        {children.map((c) => <option key={c.student_id} value={c.student_id}>{c.name} ({c.class ?? "no class"})</option>)}
      </select>
    </div>
  );
}

/** Controlled <select> without a Field wrapper, for toolbars. */
export function Pick({ label, value, onChange, options, placeholder = "Select…" }: { label: string; value: string; onChange: (v: string) => void; options: Opt[]; placeholder?: string }) {
  return (
    <div>
      <label className="label">{label}</label>
      <select className="input" value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">{placeholder}</option>
        {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
      </select>
    </div>
  );
}

export function DateInput({ label, value, onChange }: { label: string; value: string; onChange: (v: string) => void }) {
  return <div><label className="label">{label}</label><input type="date" className="input" value={value} onChange={(e) => onChange(e.target.value)} /></div>;
}

export function Toolbar({ children }: { children: ReactNode }) {
  return <div className="mb-4 flex flex-wrap items-end gap-3 [&>div]:min-w-[10rem]">{children}</div>;
}

export const DAY_NAMES = ["", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

export const hhmm = (t?: string | null) => (t ? t.slice(0, 5) : "");

/** Fetch a protected file (served from /files/..., not under /api/v1) and open it in a new tab or save it. */
export async function fetchFileBlob(url: string, params?: Record<string, unknown>) {
  const isFiles = url.startsWith("/files/");
  const fileBase = apiOrigin() || "/";
  const res = await api.get<Blob>(url, { responseType: "blob", baseURL: isFiles ? fileBase : undefined, params });
  return res.data;
}
export async function openProtectedFile(url: string) {
  if (/^https?:\/\//i.test(url)) { window.open(url, "_blank", "noopener"); return; }
  const blob = await fetchFileBlob(url);
  const href = URL.createObjectURL(blob);
  window.open(href, "_blank", "noopener");
  setTimeout(() => URL.revokeObjectURL(href), 60_000);
}
export function saveBlob(blob: Blob, filename: string) {
  const href = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = href; a.download = filename; document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(href), 10_000);
}

/** Upload via POST /files/upload (multipart) and return the stored URL. */
export async function uploadFile(file: File): Promise<string> {
  const fd = new FormData();
  fd.append("file", file);
  const { data } = await api.post<{ url: string }>("/files/upload", fd);
  return data.url;
}

export { errorMessage };

/** Section id of a child's current enrollment (parents) — comes from /me, no extra permission needed. */
export function useChildSection(studentId: string) {
  const kids = useChildren() as unknown as { student_id: string; section_id?: string | null }[];
  return { isLoading: false, data: undefined, sectionId: kids.find((k) => k.student_id === studentId)?.section_id ?? "" };
}
