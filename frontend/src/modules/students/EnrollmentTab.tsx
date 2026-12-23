import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { Badge, DataTable, Loading, Modal, SelectInput, TextInput, fmtDate, opts, useAction, useGet } from "@/components/kit";
import { Empty } from "@/components/ui";
import { useSections, sectionLabel } from "../administration/lookups";
import { FormActions } from "../administration/shared";
import type { CurrentEnrollment } from "./types";

interface Hist {
  enrollment_id: string; academic_year: string; grade: string; section: string; roll_number: number | null; enrolled_on: string; outcome: string; outcome_notes: string | null;
  report_cards: { id: string; term_name: string; percentage: number | null; overall_grade: string | null; result: string | null; status: string }[];
}

function AllocateForm({ studentId, current, onDone }: { studentId: string; current: CurrentEnrollment | null; onDone: () => void }) {
  const sections = useSections();
  const [sec, setSec] = useState("");
  const [roll, setRoll] = useState("");
  const [busy, setBusy] = useState(false);
  const run = useAction();
  const qc = useQueryClient();
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    const r = roll ? Number(roll) : undefined;
    const ok = await run(() => current
      ? api.patch(`/enrollments/${current.enrollment_id}`, { section_id: sec !== current.section_id ? sec : undefined, roll_number: r })
      : api.post("/enrollments", { student_id: studentId, section_id: sec, roll_number: r }), current ? "Enrollment updated" : "Student allocated");
    setBusy(false);
    if (ok) { qc.invalidateQueries({ queryKey: ["student", studentId] }); qc.invalidateQueries({ queryKey: ["history", studentId] }); onDone(); }
  };
  return (
    <form onSubmit={submit} className="space-y-3">
      <Loading q={sections}>{(d) => <SelectInput label="Section" required value={sec} onChange={setSec} options={opts(d.items, (s) => s.id, (s) => `${sectionLabel(s)} (${s.strength}/${s.capacity})`)} />}</Loading>
      <TextInput label="Roll number" type="number" value={roll} onChange={setRoll} hint="Leave blank to assign automatically when changing section" />
      <FormActions onCancel={onDone} busy={busy} />
    </form>
  );
}

export default function EnrollmentTab({ studentId, current, active }: { studentId: string; current: CurrentEnrollment | null; active: boolean }) {
  const { can } = useAuth();
  const hist = useGet<{ items: Hist[] }>(["history", studentId], `/students/${studentId}/history`);
  const [open, setOpen] = useState(false);
  const canEdit = current ? can("enrollments:update") : can("enrollments:create") && active;
  return (
    <div className="space-y-4">
      <div className="card">
        <div className="mb-2 flex items-center justify-between">
          <h3 className="text-sm font-semibold">Current class</h3>
          {canEdit && can("sections:read") && <button className="btn-ghost !py-1" onClick={() => setOpen(true)}>{current ? "Change section / roll no." : "Allocate to a class"}</button>}
        </div>
        {current ? <p className="text-sm">{current.grade} – {current.section}, roll no. {current.roll_number ?? "–"} <Badge>{current.status}</Badge></p> : <p className="text-sm text-ink-soft">Not enrolled in the current academic year.</p>}
      </div>
      <div className="card">
        <h3 className="mb-2 text-sm font-semibold">Enrollment history</h3>
        <Loading q={hist}>{(d) => d.items.length === 0 ? <Empty>No enrollment history yet.</Empty> : (
          <DataTable rows={d.items} rowKey={(h) => h.enrollment_id}
            columns={[
              { header: "Year", cell: (h) => h.academic_year },
              { header: "Class", cell: (h) => `${h.grade} – ${h.section}` },
              { header: "Roll", cell: (h) => h.roll_number ?? "–" },
              { header: "Enrolled", cell: (h) => fmtDate(h.enrolled_on) },
              { header: "Outcome", cell: (h) => <Badge>{h.outcome}</Badge> },
              { header: "Report cards", cell: (h) => h.report_cards.length ? h.report_cards.map((c) => `${c.term_name}: ${c.percentage ?? "–"}%${c.overall_grade ? ` (${c.overall_grade})` : ""}`).join("; ") : "–" },
            ]} />
        )}</Loading>
      </div>
      <Modal title={current ? "Change class" : "Allocate to a class"} open={open} onClose={() => setOpen(false)}>
        {open && <AllocateForm studentId={studentId} current={current} onDone={() => setOpen(false)} />}
      </Modal>
    </div>
  );
}
