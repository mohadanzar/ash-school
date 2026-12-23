import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { PageHeader, Section } from "@/components/ui";
import { DataTable, Loading, Modal, SelectInput, TextInput, opts, useAction, useGet } from "@/components/kit";
import { Section as Sec, useGrades, useSections, useYears, fullName } from "./lookups";
import { FormActions } from "./shared";

interface TeacherRow { id: string; first_name: string; last_name: string; grade_ids: number[] }

function SectionForm({ sec, yearId, onDone }: { sec?: Sec; yearId: string; onDone: () => void }) {
  const grades = useGrades();
  const [f, setF] = useState({ grade_id: sec ? String(sec.grade_id) : "", name: sec?.name ?? "", capacity: String(sec?.capacity ?? 30), room: sec?.room ?? "" });
  const [busy, setBusy] = useState(false);
  const run = useAction();
  const qc = useQueryClient();
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    const ok = await run(() => sec
      ? api.patch(`/sections/${sec.id}`, { name: f.name, capacity: Number(f.capacity), room: f.room || null })
      : api.post("/sections", { academic_year_id: yearId, grade_id: Number(f.grade_id), name: f.name, capacity: Number(f.capacity), room: f.room || null }),
      sec ? "Section updated" : "Section created");
    setBusy(false);
    if (ok) { qc.invalidateQueries({ queryKey: ["sections"] }); onDone(); }
  };
  return (
    <form onSubmit={submit} className="space-y-3">
      {!sec && <SelectInput label="Grade" required value={f.grade_id} onChange={(v) => setF({ ...f, grade_id: v })} options={opts(grades.data?.items, (g) => String(g.id), (g) => g.name)} />}
      <div className="grid grid-cols-3 gap-3">
        <TextInput label="Section name" required value={f.name} onChange={(v) => setF({ ...f, name: v })} placeholder="A" />
        <TextInput label="Capacity" type="number" required value={f.capacity} onChange={(v) => setF({ ...f, capacity: v })} />
        <TextInput label="Room" value={f.room} onChange={(v) => setF({ ...f, room: v })} />
      </div>
      <FormActions onCancel={onDone} busy={busy} />
    </form>
  );
}

function CoordinatorForm({ sec, onDone }: { sec: Sec; onDone: () => void }) {
  const teachers = useGet<{ items: TeacherRow[] }>(["teachers-all"], "/teachers", { page_size: 100 });
  const [tid, setTid] = useState(sec.coordinator_teacher_id ?? "");
  const [busy, setBusy] = useState(false);
  const run = useAction();
  const qc = useQueryClient();
  const eligible = (teachers.data?.items ?? []).filter((t) => t.grade_ids.includes(sec.grade_id));
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    const ok = await run(() => api.put(`/sections/${sec.id}/coordinator`, { teacher_id: tid || null }), tid ? "Coordinator assigned" : "Coordinator removed");
    setBusy(false);
    if (ok) { qc.invalidateQueries({ queryKey: ["sections"] }); onDone(); }
  };
  return (
    <form onSubmit={submit} className="space-y-3">
      <Loading q={teachers}>{() => (
        <SelectInput label={`Coordinator for ${sec.grade} – ${sec.name}`} value={tid} onChange={setTid} placeholder="No coordinator"
          options={opts(eligible, (t) => t.id, fullName)} />
      )}</Loading>
      <p className="text-xs text-ink-faint">Only teachers eligible for {sec.grade} are listed. A teacher can coordinate one section per year.</p>
      <FormActions onCancel={onDone} busy={busy} />
    </form>
  );
}

export default function ClassesPage() {
  const { can } = useAuth();
  const years = useYears();
  const [yearSel, setYearSel] = useState("");
  const yearId = yearSel || years.data?.items.find((y) => y.is_current)?.id || "";
  const sections = useSections(yearId, !!yearId);
  const grades = useGrades();
  const run = useAction();
  const qc = useQueryClient();
  const [modal, setModal] = useState<{ kind: "new" } | { kind: "edit" | "coord"; sec: Sec } | null>(null);

  const remove = async (s: Sec) => {
    if (!window.confirm(`Delete section ${s.grade} – ${s.name}?`)) return;
    if (await run(() => api.delete(`/sections/${s.id}`), "Section deleted")) qc.invalidateQueries({ queryKey: ["sections"] });
  };

  return (
    <>
      <PageHeader title="Classes & sections" subtitle="Grades are fixed (LKG to Grade 5); create sections per academic year."
        actions={can("sections:create") && yearId && <button className="btn-primary" onClick={() => setModal({ kind: "new" })}><Plus className="h-4 w-4" /> New section</button>} />
      <div className="mb-4 max-w-xs">
        <Loading q={years}>{(d) => <SelectInput label="Academic year" value={yearId} onChange={setYearSel} placeholder="Select year" options={opts(d.items, (y) => y.id, (y) => y.name + (y.is_current ? " (current)" : ""))} />}</Loading>
      </div>
      <div className="grid gap-4 lg:grid-cols-[1fr_16rem]">
        <Section title="Sections">
          {!yearId ? <p className="py-4 text-center text-sm text-ink-faint">No academic year available. Create and activate one first.</p> : (
            <Loading q={sections}>{(d) => (
              <DataTable rows={d.items} rowKey={(s) => s.id} empty="No sections for this year yet."
                columns={[
                  { header: "Grade", cell: (s) => s.grade },
                  { header: "Section", cell: (s) => <span className="font-medium">{s.name}</span> },
                  { header: "Strength", cell: (s) => `${s.strength} / ${s.capacity}` },
                  { header: "Room", cell: (s) => s.room ?? "–" },
                  { header: "Coordinator", cell: (s) => s.coordinator_name ?? "–" },
                  { header: "", className: "text-right", cell: (s) => (
                    <div className="flex justify-end gap-1">
                      {can("sections:update") && <button className="btn-ghost !py-1" onClick={() => setModal({ kind: "coord", sec: s })}>Coordinator</button>}
                      {can("sections:update") && <button className="btn-ghost !py-1" onClick={() => setModal({ kind: "edit", sec: s })}>Edit</button>}
                      {can("sections:delete") && <button className="btn-ghost !py-1 text-red-600" onClick={() => remove(s)}>Delete</button>}
                    </div>
                  ) },
                ]} />
            )}</Loading>
          )}
        </Section>
        <Section title="Grades">
          <Loading q={grades}>{(d) => <ul className="space-y-1 text-sm">{d.items.map((g) => <li key={g.id} className="flex justify-between"><span>{g.name}</span><span className="text-ink-faint">#{g.level_order}</span></li>)}</ul>}</Loading>
        </Section>
      </div>
      <Modal title={modal?.kind === "new" ? "New section" : modal?.kind === "coord" ? "Class coordinator" : "Edit section"} open={modal !== null} onClose={() => setModal(null)}>
        {modal?.kind === "new" && <SectionForm yearId={yearId} onDone={() => setModal(null)} />}
        {modal?.kind === "edit" && <SectionForm sec={modal.sec} yearId={yearId} onDone={() => setModal(null)} />}
        {modal?.kind === "coord" && <CoordinatorForm sec={modal.sec} onDone={() => setModal(null)} />}
      </Modal>
    </>
  );
}
