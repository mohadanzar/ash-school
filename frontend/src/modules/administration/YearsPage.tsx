import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { PageHeader, Section } from "@/components/ui";
import { Badge, DataTable, Loading, Modal, TextInput, fmtDate, useAction } from "@/components/kit";
import { Year, useYears } from "./lookups";
import { FormActions } from "./shared";

function YearForm({ year, onDone }: { year?: Year; onDone: () => void }) {
  const [f, setF] = useState({ name: year?.name ?? "", start_date: year?.start_date ?? "", end_date: year?.end_date ?? "" });
  const [busy, setBusy] = useState(false);
  const run = useAction();
  const qc = useQueryClient();
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    const ok = await run(() => (year ? api.patch(`/academic-years/${year.id}`, f) : api.post("/academic-years", f)), year ? "Academic year updated" : "Academic year created");
    setBusy(false);
    if (ok) { qc.invalidateQueries({ queryKey: ["years"] }); onDone(); }
  };
  return (
    <form onSubmit={submit} className="space-y-3">
      <TextInput label="Name" placeholder="2026-27" required value={f.name} onChange={(v) => setF({ ...f, name: v })} />
      <div className="grid grid-cols-2 gap-3">
        <TextInput label="Start date" type="date" required value={f.start_date} onChange={(v) => setF({ ...f, start_date: v })} />
        <TextInput label="End date" type="date" required value={f.end_date} onChange={(v) => setF({ ...f, end_date: v })} />
      </div>
      <FormActions onCancel={onDone} busy={busy} />
    </form>
  );
}

export default function YearsPage() {
  const { can } = useAuth();
  const q = useYears();
  const run = useAction();
  const qc = useQueryClient();
  const [modal, setModal] = useState<"new" | Year | null>(null);
  const canUpdate = can("academic_years:update");

  const act = async (y: Year, what: "activate" | "close") => {
    const msg = what === "activate" ? `Set ${y.name} as the current year? The existing current year will be closed.` : `Close ${y.name}? This cannot be undone for a current year.`;
    if (!window.confirm(msg)) return;
    const ok = await run(() => api.post(`/academic-years/${y.id}/${what}`), what === "activate" ? `${y.name} is now current` : `${y.name} closed`);
    if (ok) { qc.invalidateQueries({ queryKey: ["years"] }); qc.invalidateQueries({ queryKey: ["sections"] }); }
  };

  return (
    <>
      <PageHeader title="Academic years" subtitle="Only one year is current at a time. Activating a year closes the previous one."
        actions={can("academic_years:create") && <button className="btn-primary" onClick={() => setModal("new")}><Plus className="h-4 w-4" /> New year</button>} />
      <Section title="Years">
        <Loading q={q}>{(d) => (
          <DataTable rows={d.items} rowKey={(y) => y.id} empty="No academic years yet. Create one to get started."
            columns={[
              { header: "Name", cell: (y) => <span className="font-medium">{y.name}{y.is_current && <span className="ml-2"><Badge tone="good">current</Badge></span>}</span> },
              { header: "Start", cell: (y) => fmtDate(y.start_date) },
              { header: "End", cell: (y) => fmtDate(y.end_date) },
              { header: "Status", cell: (y) => <Badge tone={y.status === "active" ? "good" : y.status === "closed" ? "neutral" : "warn"}>{y.status}</Badge> },
              { header: "", className: "text-right", cell: (y) => canUpdate && (
                <div className="flex justify-end gap-1">
                  {y.status !== "closed" && !y.is_current && <button className="btn-ghost !py-1" onClick={() => act(y, "activate")}>Set current</button>}
                  {y.status !== "closed" && <button className="btn-ghost !py-1" onClick={() => act(y, "close")}>Close</button>}
                  <button className="btn-ghost !py-1" onClick={() => setModal(y)}>Edit</button>
                </div>
              ) },
            ]} />
        )}</Loading>
      </Section>
      <Modal title={modal === "new" ? "New academic year" : "Edit academic year"} open={modal !== null} onClose={() => setModal(null)}>
        {modal !== null && <YearForm year={modal === "new" ? undefined : modal} onDone={() => setModal(null)} />}
      </Modal>
    </>
  );
}
