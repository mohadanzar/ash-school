import { useState } from "react";
import { Link } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { api, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { Stat, money } from "@/components/ui";
import { Checkbox, Loading, useToast, useGet, opts, fmtDate } from "@/components/kit";
import { Filters, Inline, num, useGrades, useSections } from "./common";

interface PendingRow {
  student_id: string; name: string; admission_number: string; grade: string; section: string; total_due: number; max_days_overdue: number; oldest_due_date: string;
  invoices: { id: string; invoice_number: string; balance: number; due_date: string; last_reminder_at: string | null }[];
  guardians: { name: string; phone: string | null; email: string | null; is_primary: boolean }[];
}
interface Pending { total_students: number; total_due: number; items: PendingRow[] }

export default function PendingTab() {
  const { can } = useAuth();
  const toast = useToast();
  const qc = useQueryClient();
  const [grade, setGrade] = useState("");
  const [section, setSection] = useState("");
  const [minDays, setMinDays] = useState("0");
  const [sel, setSel] = useState<string[]>([]);
  const [force, setForce] = useState(false);
  const grades = useGrades();
  const sections = useSections(grade);
  const q = useGet<Pending>(["fee-pending"], "/fees/pending", { grade_id: grade, section_id: section, min_days_overdue: minDays });

  const remind = async (body: Record<string, unknown>) => {
    try {
      const r = (await api.post<{ reminders_sent: number; skipped_recently_reminded: number; no_contact_details: number }>("/fees/pending/remind", { ...body, force, min_days_overdue: Math.max(1, num(minDays)) })).data;
      setSel([]);
      qc.invalidateQueries({ queryKey: ["fee-pending"] });
      toast(`Reminders sent: ${r.reminders_sent}. Skipped (recently reminded): ${r.skipped_recently_reminded}. No contact details: ${r.no_contact_details}.`);
    } catch (e) { toast(errorMessage(e), "err"); }
  };
  return (
    <>
      <Filters>
        <Inline label="Grade"><select className="input" value={grade} onChange={(e) => { setGrade(e.target.value); setSection(""); }}><option value="">All</option>{opts(grades.data?.items, (g) => String(g.id), (g) => g.name).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</select></Inline>
        <Inline label="Section"><select className="input" value={section} disabled={!grade} onChange={(e) => setSection(e.target.value)}><option value="">All</option>{opts(sections.data?.items, (s) => s.id, (s) => s.name).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</select></Inline>
        <Inline label="Min. days overdue"><input className="input" type="number" min={0} value={minDays} onChange={(e) => setMinDays(e.target.value)} /></Inline>
      </Filters>
      <Loading q={q}>{(d) => (
        <>
          <div className="mb-4 grid gap-4 sm:grid-cols-2"><Stat label="Students with dues" value={d.total_students} /><Stat label="Total due" value={money(d.total_due)} tone="warn" /></div>
          {can("fees:remind") && (
            <div className="mb-3 flex flex-wrap items-center gap-3">
              <button className="btn-primary" disabled={!sel.length} onClick={() => remind({ student_ids: sel })}>Send reminder to selected ({sel.length})</button>
              <button className="btn-ghost" disabled={!grade && !section} onClick={() => remind(section ? { section_id: section } : { grade_id: Number(grade) })}>Remind all in filter</button>
              <Checkbox label="Resend even if reminded recently" checked={force} onChange={setForce} />
            </div>
          )}
          <div className="card overflow-x-auto">
            {d.items.length === 0 ? <p className="py-4 text-center text-sm text-ink-faint">No pending dues for this filter.</p> : (
              <table className="w-full">
                <thead><tr>{can("fees:remind") && <th className="th w-8" />}{["Student", "Class", "Due", "Days overdue", "Invoices", "Guardian"].map((h) => <th key={h} className="th">{h}</th>)}</tr></thead>
                <tbody>
                  {d.items.map((r) => {
                    const g = r.guardians[0];
                    return (
                      <tr key={r.student_id} className="border-t border-black/5">
                        {can("fees:remind") && <td className="td"><input type="checkbox" aria-label={`Select ${r.name}`} checked={sel.includes(r.student_id)} onChange={(e) => setSel(e.target.checked ? [...sel, r.student_id] : sel.filter((x) => x !== r.student_id))} /></td>}
                        <td className="td">{r.name}<div className="text-xs text-ink-faint">{r.admission_number}</div></td>
                        <td className="td">{r.grade} {r.section}</td>
                        <td className="td font-medium">{money(r.total_due)}</td>
                        <td className="td">{r.max_days_overdue}<div className="text-xs text-ink-faint">since {fmtDate(r.oldest_due_date)}</div></td>
                        <td className="td">{r.invoices.map((i) => <Link key={i.id} className="mr-2 text-brand-700 underline" to={`/fees/invoices/${i.id}`}>{i.invoice_number}</Link>)}</td>
                        <td className="td">{g ? <>{g.name}<div className="text-xs text-ink-faint">{g.phone ?? g.email ?? ""}</div></> : <span className="text-ink-faint">No contact</span>}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            )}
          </div>
        </>
      )}</Loading>
    </>
  );
}
