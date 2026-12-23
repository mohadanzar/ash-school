import { ReactNode } from "react";
import { Badge, useGet } from "@/components/kit";

export interface ExamRow { id: string; name: string; grade_id: number; status: string }
export const useExams = () => useGet<{ items: ExamRow[] }>(["exams-all"], "/exams", { page_size: 100 });
export interface SectionRow { id: string; name: string; grade: string }
export const useSectionList = () => useGet<{ items: SectionRow[] }>(["sections-all"], "/sections");

export const CHART = { a: "#3b8f6a", b: "#d97706", c: "#6366f1", d: "#dc2626" };

export function Severity({ value }: { value: string }) {
  return <Badge tone={value === "alert" ? "bad" : value === "watch" || value === "warning" ? "warn" : "neutral"}>{value}</Badge>;
}

export function Narrative({ children }: { children: ReactNode }) {
  return <div className="mb-4 rounded-lg border border-brand-100 bg-brand-50 px-4 py-3 text-sm text-brand-900">{children}</div>;
}

/** Minimal markdown: paragraphs, bullet/numbered lists, **bold**, *italic*, `code`. Rendered as React nodes (no raw HTML). */
function inline(text: string): ReactNode[] {
  const out: ReactNode[] = [];
  const re = /(\*\*[^*]+\*\*|`[^`]+`|\*[^*\s][^*]*\*)/g;
  let last = 0; let m: RegExpExecArray | null; let k = 0;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index));
    const t = m[0];
    if (t.startsWith("**")) out.push(<strong key={k++}>{t.slice(2, -2)}</strong>);
    else if (t.startsWith("`")) out.push(<code key={k++} className="rounded bg-black/5 px-1 text-[0.85em]">{t.slice(1, -1)}</code>);
    else out.push(<em key={k++}>{t.slice(1, -1)}</em>);
    last = m.index + t.length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

export function Markdown({ text }: { text: string }) {
  const blocks: ReactNode[] = [];
  let list: { ordered: boolean; items: string[] } | null = null;
  let para: string[] = [];
  const flushPara = () => { if (para.length) { blocks.push(<p key={blocks.length}>{inline(para.join(" "))}</p>); para = []; } };
  const flushList = () => {
    if (!list) return;
    const Tag = list.ordered ? "ol" : "ul";
    blocks.push(<Tag key={blocks.length} className={list.ordered ? "ml-5 list-decimal" : "ml-5 list-disc"}>{list.items.map((i, n) => <li key={n}>{inline(i)}</li>)}</Tag>);
    list = null;
  };
  for (const line of text.split("\n")) {
    const b = /^\s*[-*]\s+(.*)$/.exec(line); const n = /^\s*\d+[.)]\s+(.*)$/.exec(line); const h = /^#{1,4}\s+(.*)$/.exec(line);
    if (b || n) { flushPara(); const ordered = !!n; if (list && list.ordered !== ordered) flushList(); list ??= { ordered, items: [] }; list.items.push((b ?? n)![1]); }
    else if (h) { flushPara(); flushList(); blocks.push(<p key={blocks.length} className="font-semibold">{inline(h[1])}</p>); }
    else if (!line.trim()) { flushPara(); flushList(); }
    else { flushList(); para.push(line.trim()); }
  }
  flushPara(); flushList();
  return <div className="space-y-2 text-sm leading-relaxed">{blocks}</div>;
}
