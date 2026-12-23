import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { PageHeader, Section } from "@/components/ui";
import { Badge, Checkbox, DataTable, Loading, Modal, SelectInput, TextInput, opts, useAction, useGet } from "@/components/kit";
import { Subject, useGrades, useSubjects, nnum } from "./lookups";
import { FormActions } from "./shared";

const TYPES = ["core", "language", "activity", "co_scholastic"].map((t) => ({ value: t, label: t.replace("_", "-") }));

function SubjectForm({ subject, onDone }: { subject?: Subject; onDone: () => void }) {
  const [f, setF] = useState({ code: subject?.code ?? "", name: subject?.name ?? "", subject_type: subject?.subject_type ?? "core", is_graded: subject?.is_graded ?? true });
  const [busy, setBusy] = useState(false);
  const run = useAction();
  const qc = useQueryClient();
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    const ok = await run(() => subject
      ? api.patch(`/subjects/${subject.id}`, { name: f.name, subject_type: f.subject_type, is_graded: f.is_graded })
      : api.post("/subjects", f), subject ? "Subject updated" : "Subject created");
    setBusy(false);
    if (ok) { qc.invalidateQueries({ queryKey: ["subjects"] }); onDone(); }
  };
  return (
    <form onSubmit={submit} className="space-y-3">
      <div className="grid grid-cols-2 gap-3">
        {!subject && <TextInput label="Code" required value={f.code} onChange={(v) => setF({ ...f, code: v })} />}
        <TextInput label="Name" required value={f.name} onChange={(v) => setF({ ...f, name: v })} />
      </div>
      <SelectInput label="Type" value={f.subject_type} onChange={(v) => setF({ ...f, subject_type: v })} options={TYPES} />
      <Checkbox label="Graded (appears in marks and report cards)" checked={f.is_graded} onChange={(v) => setF({ ...f, is_graded: v })} />
      <FormActions onCancel={onDone} busy={busy} />
    </form>
  );
}

interface MapRow { subject_id: string; periods_per_week: number | null; max_marks: number | null }

function GradeMapping({ subjects }: { subjects: Subject[] }) {
  const { can } = useAuth();
  const grades = useGrades();
  const [gid, setGid] = useState("");
  const mapped = useGet<{ items: MapRow[] }>(["grade-subjects", gid], gid ? `/grades/${gid}/subjects` : "/grades", {}, !!gid);
  const [rows, setRows] = useState<Record<string, { on: boolean; periods: string; marks: string }>>({});
  const [busy, setBusy] = useState(false);
  const run = useAction();
  const qc = useQueryClient();
  const editable = can("subjects:update");

  useEffect(() => {
    if (!gid || !mapped.data) return;
    const m = new Map(mapped.data.items.map((i) => [i.subject_id, i]));
    setRows(Object.fromEntries(subjects.map((s) => {
      const x = m.get(s.id);
      return [s.id, { on: !!x, periods: String(x?.periods_per_week ?? ""), marks: String(x?.max_marks ?? "") }];
    })));
  }, [gid, mapped.data, subjects]);

  const save = async () => {
    const items = subjects.filter((s) => rows[s.id]?.on).map((s) => ({ subject_id: s.id, periods_per_week: nnum(rows[s.id].periods), max_marks: nnum(rows[s.id].marks) }));
    setBusy(true);
    const ok = await run(() => api.put(`/grades/${gid}/subjects`, items), "Grade subjects saved");
    setBusy(false);
    if (ok) qc.invalidateQueries({ queryKey: ["grade-subjects"] });
  };
  const set = (id: string, patch: Partial<{ on: boolean; periods: string; marks: string }>) => setRows((r) => ({ ...r, [id]: { ...r[id], ...patch } }));

  return (
    <Section title="Subjects taught per grade">
      <div className="mb-3 max-w-xs">
        <Loading q={grades}>{(d) => <SelectInput label="Grade" value={gid} onChange={setGid} options={opts(d.items, (g) => String(g.id), (g) => g.name)} />}</Loading>
      </div>
      {gid && (
        <Loading q={mapped}>{() => (
          <>
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead><tr><th className="th">Taught</th><th className="th">Subject</th><th className="th">Periods / week</th><th className="th">Max marks</th></tr></thead>
                <tbody>
                  {subjects.map((s) => {
                    const r = rows[s.id] ?? { on: false, periods: "", marks: "" };
                    return (
                      <tr key={s.id} className="border-t border-black/5">
                        <td className="td"><input type="checkbox" disabled={!editable} checked={r.on} onChange={(e) => set(s.id, { on: e.target.checked })} /></td>
                        <td className="td">{s.name}</td>
                        <td className="td"><input className="input !w-24" type="number" min={0} max={40} disabled={!editable || !r.on} value={r.periods} onChange={(e) => set(s.id, { periods: e.target.value })} /></td>
                        <td className="td"><input className="input !w-24" type="number" min={1} max={1000} disabled={!editable || !r.on} value={r.marks} onChange={(e) => set(s.id, { marks: e.target.value })} /></td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            {editable && <div className="mt-3 flex justify-end"><button className="btn-primary" disabled={busy} onClick={save}>{busy ? "Saving…" : "Save mapping"}</button></div>}
          </>
        )}</Loading>
      )}
    </Section>
  );
}

export default function SubjectsPage() {
  const { can } = useAuth();
  const q = useSubjects();
  const run = useAction();
  const qc = useQueryClient();
  const [modal, setModal] = useState<"new" | Subject | null>(null);

  const remove = async (s: Subject) => {
    if (!window.confirm(`Delete subject ${s.name}?`)) return;
    if (await run(() => api.delete(`/subjects/${s.id}`), "Subject deleted")) { qc.invalidateQueries({ queryKey: ["subjects"] }); qc.invalidateQueries({ queryKey: ["grade-subjects"] }); }
  };

  return (
    <>
      <PageHeader title="Subjects" subtitle="The subject catalogue and which subjects each grade studies."
        actions={can("subjects:create") && <button className="btn-primary" onClick={() => setModal("new")}><Plus className="h-4 w-4" /> New subject</button>} />
      <div className="space-y-4">
        <Section title="Catalogue">
          <Loading q={q}>{(d) => (
            <DataTable rows={d.items} rowKey={(s) => s.id} empty="No subjects yet."
              columns={[
                { header: "Code", cell: (s) => s.code },
                { header: "Name", cell: (s) => <span className="font-medium">{s.name}</span> },
                { header: "Type", cell: (s) => <Badge tone="neutral">{s.subject_type}</Badge> },
                { header: "Graded", cell: (s) => (s.is_graded ? "Yes" : "No") },
                { header: "", className: "text-right", cell: (s) => (
                  <div className="flex justify-end gap-1">
                    {can("subjects:update") && <button className="btn-ghost !py-1" onClick={() => setModal(s)}>Edit</button>}
                    {can("subjects:delete") && <button className="btn-ghost !py-1 text-red-600" onClick={() => remove(s)}>Delete</button>}
                  </div>
                ) },
              ]} />
          )}</Loading>
        </Section>
        {q.data && <GradeMapping subjects={q.data.items} />}
      </div>
      <Modal title={modal === "new" ? "New subject" : "Edit subject"} open={modal !== null} onClose={() => setModal(null)}>
        {modal !== null && <SubjectForm subject={modal === "new" ? undefined : modal} onDone={() => setModal(null)} />}
      </Modal>
    </>
  );
}
