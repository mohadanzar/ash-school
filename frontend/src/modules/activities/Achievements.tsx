import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Plus } from "lucide-react";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { PageHeader } from "@/components/ui";
import { Badge, Checkbox, DataTable, Loading, Modal, SelectInput, Tabs, TextArea, TextInput, fmtDate, opts, today, useAction, useGet } from "@/components/kit";
import { StudentPicker, useCategories, useSports } from "./lib";

interface Ach { id: string; title: string; level: string; position: string | null; certificate_url: string | null; achieved_on: string | null; category_id: number }
interface Talent { id: string; sport_id: number; sport: string | null; skill_level: string; rating: number | null; strengths: string | null; recommended_for_training: boolean; coach_notes: string | null }
interface Fit { id: string; recorded_on: string; height_cm: number | null; weight_kg: number | null; endurance_score: number | null; flexibility_score: number | null; notes: string | null }
const LEVELS = ["class", "school", "inter_school", "district", "state", "national"];
const SKILLS = ["beginner", "intermediate", "advanced", "elite"];
const label = (s: string) => s.replace(/_/g, " ");

export default function Achievements() {
  const { me, persona } = useAuth();
  const children = (me?.children as { student_id: string; name: string }[] | undefined) ?? [];
  const [student, setStudent] = useState(persona === "parent" && children.length === 1 ? children[0].student_id : "");
  const [name, setName] = useState("");
  const [tab, setTab] = useState("achievements");
  return (
    <>
      <PageHeader title="Achievements and fitness" subtitle="Awards, sports talent and fitness records for a student" />
      <div className="card mb-4"><StudentPicker value={student} onChange={(id, n) => { setStudent(id); setName(n); }} /></div>
      {!student ? <div className="card text-center text-sm text-ink-faint">Select a student to see their record.</div> : (
        <>
          <Tabs tabs={[{ id: "achievements", label: "Achievements" }, { id: "talent", label: "Sports talent" }, { id: "fitness", label: "Fitness" }]} value={tab} onChange={setTab} />
          {tab === "achievements" && <AchList sid={student} name={name} />}
          {tab === "talent" && <TalentList sid={student} />}
          {tab === "fitness" && <FitnessList sid={student} />}
        </>
      )}
    </>
  );
}

function AchList({ sid, name }: { sid: string; name: string }) {
  const { can } = useAuth();
  const qc = useQueryClient();
  const run = useAction();
  const cats = useCategories();
  const q = useGet<{ items: Ach[] }>(["achievements", sid], `/students/${sid}/achievements`);
  const [open, setOpen] = useState(false);
  const [f, setF] = useState({ category_id: "", title: "", level: "school", position: "", certificate_url: "", achieved_on: today() });
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const ok = await run(() => api.post(`/students/${sid}/achievements`, { category_id: Number(f.category_id), title: f.title, level: f.level, position: f.position || null, certificate_url: f.certificate_url || null, achieved_on: f.achieved_on || null }), "Achievement added");
    if (ok) { setOpen(false); qc.invalidateQueries({ queryKey: ["achievements", sid] }); }
  };
  return (
    <div className="card">
      {can("activities:update") && <div className="mb-3 flex justify-end"><button className="btn-primary" onClick={() => setOpen(true)}><Plus className="mr-1 h-4 w-4" />Add achievement</button></div>}
      <Loading q={q}>{(d) => (
        <DataTable rows={d.items} rowKey={(a) => a.id} empty={`No achievements recorded${name ? ` for ${name}` : ""} yet.`}
          columns={[
            { header: "Achievement", cell: (a) => a.title }, { header: "Level", cell: (a) => <Badge tone="neutral">{label(a.level)}</Badge> },
            { header: "Position", cell: (a) => a.position ?? "–" }, { header: "Date", cell: (a) => fmtDate(a.achieved_on) },
            { header: "Certificate", cell: (a) => a.certificate_url ? <a className="text-brand-600 underline" href={a.certificate_url} target="_blank" rel="noreferrer">View</a> : "–" },
          ]} />
      )}</Loading>
      <Modal title="Add achievement" open={open} onClose={() => setOpen(false)}>
        <form onSubmit={submit} className="space-y-3">
          <TextInput label="Title" value={f.title} onChange={(v) => setF({ ...f, title: v })} required />
          <SelectInput label="Category" value={f.category_id} onChange={(v) => setF({ ...f, category_id: v })} options={opts(cats.data?.items, (c) => String(c.id), (c) => c.name)} required />
          <SelectInput label="Level" value={f.level} onChange={(v) => setF({ ...f, level: v })} options={LEVELS.map((l) => ({ value: l, label: label(l) }))} required />
          <TextInput label="Position (optional)" value={f.position} onChange={(v) => setF({ ...f, position: v })} placeholder="1st, Winner..." />
          <TextInput label="Date" type="date" value={f.achieved_on} onChange={(v) => setF({ ...f, achieved_on: v })} />
          <TextInput label="Certificate link (optional)" type="url" value={f.certificate_url} onChange={(v) => setF({ ...f, certificate_url: v })} />
          <div className="flex justify-end gap-2"><button type="button" className="btn-ghost" onClick={() => setOpen(false)}>Cancel</button><button className="btn-primary">Save</button></div>
        </form>
      </Modal>
    </div>
  );
}

function TalentList({ sid }: { sid: string }) {
  const { can } = useAuth();
  const qc = useQueryClient();
  const run = useAction();
  const sports = useSports();
  const q = useGet<{ items: Talent[] }>(["talent", sid], `/students/${sid}/talent-profiles`);
  const [open, setOpen] = useState(false);
  const [f, setF] = useState({ sport_id: "", skill_level: "beginner", rating: "", strengths: "", recommended: false, coach_notes: "" });
  const edit = (t: Talent) => { setF({ sport_id: String(t.sport_id), skill_level: t.skill_level, rating: String(t.rating ?? ""), strengths: t.strengths ?? "", recommended: t.recommended_for_training, coach_notes: t.coach_notes ?? "" }); setOpen(true); };
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const ok = await run(() => api.put(`/students/${sid}/talent-profiles/${f.sport_id}`, { skill_level: f.skill_level, rating: f.rating ? Number(f.rating) : null, strengths: f.strengths || null, recommended_for_training: f.recommended, coach_notes: f.coach_notes || null }), "Talent profile saved");
    if (ok) { setOpen(false); qc.invalidateQueries({ queryKey: ["talent", sid] }); }
  };
  return (
    <div className="card">
      {can("activities:update") && <div className="mb-3 flex justify-end"><button className="btn-primary" onClick={() => { setF({ sport_id: "", skill_level: "beginner", rating: "", strengths: "", recommended: false, coach_notes: "" }); setOpen(true); }}><Plus className="mr-1 h-4 w-4" />Assess sport</button></div>}
      <Loading q={q}>{(d) => (
        <DataTable rows={d.items} rowKey={(t) => t.id} empty="No talent assessments yet."
          columns={[
            { header: "Sport", cell: (t) => t.sport }, { header: "Level", cell: (t) => <Badge tone="neutral">{t.skill_level}</Badge> }, { header: "Rating", cell: (t) => t.rating ?? "–" },
            { header: "Strengths", cell: (t) => t.strengths ?? "–" }, { header: "Training", cell: (t) => t.recommended_for_training ? <Badge tone="good">recommended</Badge> : "–" },
            { header: "", cell: (t) => can("activities:update") ? <button className="btn-ghost !py-1" onClick={() => edit(t)}>Edit</button> : null },
          ]} />
      )}</Loading>
      <Modal title="Sports talent assessment" open={open} onClose={() => setOpen(false)}>
        <form onSubmit={submit} className="space-y-3">
          <SelectInput label="Sport" value={f.sport_id} onChange={(v) => setF({ ...f, sport_id: v })} options={opts(sports.data?.items, (s) => String(s.id), (s) => s.name)} required />
          <SelectInput label="Skill level" value={f.skill_level} onChange={(v) => setF({ ...f, skill_level: v })} options={SKILLS.map((s) => ({ value: s, label: s }))} required />
          <TextInput label="Rating (1 to 10)" type="number" value={f.rating} onChange={(v) => setF({ ...f, rating: v })} />
          <TextInput label="Strengths" value={f.strengths} onChange={(v) => setF({ ...f, strengths: v })} />
          <TextArea label="Coach notes" value={f.coach_notes} onChange={(v) => setF({ ...f, coach_notes: v })} />
          <Checkbox label="Recommended for training" checked={f.recommended} onChange={(v) => setF({ ...f, recommended: v })} />
          <div className="flex justify-end gap-2"><button type="button" className="btn-ghost" onClick={() => setOpen(false)}>Cancel</button><button className="btn-primary">Save</button></div>
        </form>
      </Modal>
    </div>
  );
}

function FitnessList({ sid }: { sid: string }) {
  const { can } = useAuth();
  const qc = useQueryClient();
  const run = useAction();
  const q = useGet<{ items: Fit[] }>(["fitness", sid], `/students/${sid}/fitness`);
  const [open, setOpen] = useState(false);
  const [f, setF] = useState({ recorded_on: today(), height_cm: "", weight_kg: "", endurance_score: "", flexibility_score: "", notes: "" });
  const num = (v: string) => (v ? Number(v) : null);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const ok = await run(() => api.post(`/students/${sid}/fitness`, { recorded_on: f.recorded_on || null, height_cm: num(f.height_cm), weight_kg: num(f.weight_kg), endurance_score: num(f.endurance_score), flexibility_score: num(f.flexibility_score), notes: f.notes || null }), "Fitness record added");
    if (ok) { setOpen(false); qc.invalidateQueries({ queryKey: ["fitness", sid] }); }
  };
  return (
    <div className="space-y-4">
      <Loading q={q}>{(d) => (
        <>
          {d.items.length > 1 && (
            <div className="card h-64">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={[...d.items].reverse()}>
                  <CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="recorded_on" fontSize={11} /><YAxis fontSize={11} /><Tooltip /><Legend />
                  <Line type="monotone" dataKey="endurance_score" name="Endurance" stroke="#237a65" connectNulls />
                  <Line type="monotone" dataKey="flexibility_score" name="Flexibility" stroke="#d97706" connectNulls />
                </LineChart>
              </ResponsiveContainer>
            </div>
          )}
          <div className="card">
            {can("activities:update") && <div className="mb-3 flex justify-end"><button className="btn-primary" onClick={() => setOpen(true)}><Plus className="mr-1 h-4 w-4" />Add record</button></div>}
            <DataTable rows={d.items} rowKey={(r) => r.id} empty="No fitness records yet."
              columns={[
                { header: "Date", cell: (r) => fmtDate(r.recorded_on) }, { header: "Height (cm)", cell: (r) => r.height_cm ?? "–" }, { header: "Weight (kg)", cell: (r) => r.weight_kg ?? "–" },
                { header: "Endurance", cell: (r) => r.endurance_score ?? "–" }, { header: "Flexibility", cell: (r) => r.flexibility_score ?? "–" }, { header: "Notes", cell: (r) => r.notes ?? "" },
              ]} />
          </div>
        </>
      )}</Loading>
      <Modal title="Add fitness record" open={open} onClose={() => setOpen(false)}>
        <form onSubmit={submit} className="space-y-3">
          <TextInput label="Date" type="date" value={f.recorded_on} onChange={(v) => setF({ ...f, recorded_on: v })} />
          <div className="grid grid-cols-2 gap-3">
            <TextInput label="Height (cm)" type="number" value={f.height_cm} onChange={(v) => setF({ ...f, height_cm: v })} />
            <TextInput label="Weight (kg)" type="number" value={f.weight_kg} onChange={(v) => setF({ ...f, weight_kg: v })} />
            <TextInput label="Endurance (1-10)" type="number" value={f.endurance_score} onChange={(v) => setF({ ...f, endurance_score: v })} />
            <TextInput label="Flexibility (1-10)" type="number" value={f.flexibility_score} onChange={(v) => setF({ ...f, flexibility_score: v })} />
          </div>
          <TextArea label="Notes" value={f.notes} onChange={(v) => setF({ ...f, notes: v })} />
          <div className="flex justify-end gap-2"><button type="button" className="btn-ghost" onClick={() => setOpen(false)}>Cancel</button><button className="btn-primary">Save</button></div>
        </form>
      </Modal>
    </div>
  );
}
