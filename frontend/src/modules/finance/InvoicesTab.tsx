import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { ErrorBox, Spinner, money } from "@/components/ui";
import { Badge, Checkbox, DataTable, Modal, Pager, SelectInput, TextInput, opts, fmtDate, useAction, useGet, usePaged } from "@/components/kit";
import { Filters, Inline, thisMonth, useGrades, useSections, num } from "./common";
import { errorMessage } from "@/lib/api";

export interface InvoiceRow {
  id: string; invoice_number: string; billing_period: string; due_date: string; total_amount: number; paid_amount: number; balance: number; status: string;
  student: { name: string; admission_number: string; grade: string; section: string } | null;
}
const STATUS = ["pending", "partial", "paid", "overdue", "cancelled"].map((s) => ({ value: s, label: s }));

export default function InvoicesTab() {
  const { can } = useAuth();
  const nav = useNavigate();
  const [status, setStatus] = useState("");
  const [period, setPeriod] = useState("");
  const [grade, setGrade] = useState("");
  const [section, setSection] = useState("");
  const [gen, setGen] = useState(false);
  const grades = useGrades();
  const sections = useSections(grade);
  const q = usePaged<InvoiceRow>("fee-invoices", "/fees/invoices", { status, billing_period: period, section_id: section });
  return (
    <>
      <Filters>
        <Inline label="Status"><select className="input" value={status} onChange={(e) => { setStatus(e.target.value); q.setPage(1); }}><option value="">All</option>{STATUS.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}</select></Inline>
        <Inline label="Billing month"><input className="input" type="month" value={period} onChange={(e) => { setPeriod(e.target.value); q.setPage(1); }} /></Inline>
        <Inline label="Grade"><select className="input" value={grade} onChange={(e) => { setGrade(e.target.value); setSection(""); q.setPage(1); }}><option value="">All</option>{opts(grades.data?.items, (g) => String(g.id), (g) => g.name).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</select></Inline>
        <Inline label="Section"><select className="input" value={section} disabled={!grade} onChange={(e) => { setSection(e.target.value); q.setPage(1); }}><option value="">All</option>{opts(sections.data?.items, (s) => s.id, (s) => s.name).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</select></Inline>
        {can("fees:invoice") && <button className="btn-primary ml-auto" onClick={() => setGen(true)}>Generate invoices</button>}
      </Filters>
      <div className="card">
        {q.isLoading ? <Spinner /> : q.error ? <ErrorBox message={errorMessage(q.error)} /> : (
          <>
            <DataTable rows={q.data?.items ?? []} rowKey={(r) => r.id} onRowClick={(r) => nav(`/fees/invoices/${r.id}`)} empty="No invoices match these filters."
              columns={[
                { header: "Invoice", cell: (r) => r.invoice_number },
                { header: "Student", cell: (r) => r.student ? `${r.student.name} (${r.student.grade} ${r.student.section})` : "–" },
                { header: "Period", cell: (r) => r.billing_period },
                { header: "Due", cell: (r) => fmtDate(r.due_date) },
                { header: "Total", cell: (r) => money(r.total_amount), className: "text-right" },
                { header: "Balance", cell: (r) => money(r.balance), className: "text-right" },
                { header: "Status", cell: (r) => <Badge>{r.status}</Badge> },
              ]} />
            <Pager page={q.page} pageSize={20} total={q.data?.total ?? 0} onPage={q.setPage} />
          </>
        )}
      </div>
      {gen && <GenerateModal onClose={() => setGen(false)} />}
    </>
  );
}

function GenerateModal({ onClose }: { onClose: () => void }) {
  const run = useAction();
  const qc = useQueryClient();
  const [grade, setGrade] = useState("");
  const [section, setSection] = useState("");
  const [period, setPeriod] = useState(thisMonth());
  const [due, setDue] = useState("");
  const [cats, setCats] = useState<number[]>([]);
  const [result, setResult] = useState<Record<string, number> | null>(null);
  const [busy, setBusy] = useState(false);
  const grades = useGrades();
  const sections = useSections(grade);
  const categories = useGet<{ items: { id: number; name: string }[] }>(["fee-categories"], "/fees/categories");
  const submit = async () => {
    setBusy(true);
    await run(async () => {
      const body: Record<string, unknown> = { billing_period: period };
      if (section) body.section_id = section; else body.grade_id = Number(grade);
      if (due) body.due_date = due;
      if (cats.length) body.fee_category_ids = cats;
      setResult((await api.post("/fees/invoices/generate", body)).data);
      qc.invalidateQueries({ queryKey: ["fee-invoices"] });
    }, "Invoices generated");
    setBusy(false);
  };
  return (
    <Modal title="Generate invoices" open onClose={onClose}>
      <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); submit(); }}>
        <SelectInput label="Grade" value={grade} onChange={(v) => { setGrade(v); setSection(""); }} options={opts(grades.data?.items, (g) => String(g.id), (g) => g.name)} required />
        <SelectInput label="Section (optional, limits to one section)" value={section} onChange={setSection} options={opts(sections.data?.items, (s) => s.id, (s) => s.name)} placeholder="Whole grade" />
        <TextInput label="Billing month" type="month" value={period} onChange={setPeriod} required />
        <TextInput label="Due date (optional)" type="date" value={due} onChange={setDue} hint="Defaults to the fee structure's due day." />
        <div>
          <div className="label">Only these fee categories (optional)</div>
          <div className="grid grid-cols-2 gap-1">
            {(categories.data?.items ?? []).map((c) => <Checkbox key={c.id} label={c.name} checked={cats.includes(c.id)} onChange={(v) => setCats(v ? [...cats, c.id] : cats.filter((x) => x !== c.id))} />)}
          </div>
        </div>
        {result && (
          <div className="rounded-lg bg-brand-50 p-3 text-sm">
            Created <b>{num(result.created)}</b> · already existed {num(result.already_existed)} · no fee assignment {num(result.no_fee_assignment)} · nothing due this period {num(result.nothing_due_this_period)}
          </div>
        )}
        <div className="flex justify-end gap-2">
          <button type="button" className="btn-ghost" onClick={onClose}>Close</button>
          <button className="btn-primary" disabled={busy || !grade || !period}>Generate</button>
        </div>
      </form>
    </Modal>
  );
}
