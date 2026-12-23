import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Plus } from "lucide-react";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { PageHeader } from "@/components/ui";
import { Badge, Checkbox, DataTable, Loading, Modal, SelectInput, Tabs, TextArea, TextInput, fmtDate, opts, useAction, useGet, useToast } from "@/components/kit";
import { CheckList, fmtDateTime, useGrades } from "../communication/lib";
import { ActivityEvent, EventForm } from "./Events";
import { useSectionOptions, useSectionStudents, useSports } from "./lib";

interface SportItem { id: string; sport_id: number; sport: string; grade_id: number; gender_category: string; max_participants: number | null }
interface EventDetailData extends ActivityEvent { participant_count: number; sport_items: SportItem[] }
interface Participant { id: string; enrollment_id: string; student_id: string; name: string; section: string; sport_item_id: string | null; sport: string | null; gender_category: string | null; team_name: string | null; result_position: number | null; score: number | null; parental_consent: boolean }
interface Board { categories: { sport_item_id: string | null; sport: string | null; gender_category: string | null; grade_id: number | null; winners: { position: number; name: string; section: string; score: number | null; team_name: string | null }[] }[] }
interface Project { id: string; title: string; description: string | null; category: string; score: number | null; award: string | null; media_url: string | null; members: { enrollment_id: string; name: string }[] }

const NEXT: Record<string, string[]> = { planned: ["open", "ongoing", "cancelled"], open: ["ongoing", "cancelled", "planned"], ongoing: ["completed", "cancelled"], completed: [], cancelled: [] };
const NEXT_LABEL: Record<string, string> = { open: "Open registration", planned: "Move back to planned", ongoing: "Start event", completed: "Mark completed", cancelled: "Cancel event" };

export default function EventDetail() {
  const { id = "" } = useParams();
  const { can } = useAuth();
  const qc = useQueryClient();
  const run = useAction();
  const q = useGet<EventDetailData>(["event", id], `/events/${id}`);
  const [tab, setTab] = useState("overview");
  const [edit, setEdit] = useState(false);
  const refresh = () => { qc.invalidateQueries({ queryKey: ["event", id] }); qc.invalidateQueries({ queryKey: ["events"] }); };
  return (
    <>
      <Link to="/events" className="mb-2 inline-flex items-center gap-1 text-sm text-ink-soft hover:text-ink"><ArrowLeft className="h-4 w-4" />All events</Link>
      <Loading q={q}>{(e) => (
        <>
          <PageHeader title={e.title} subtitle={`${e.event_type.replace(/_/g, " ")} · ${fmtDateTime(e.start_at)}${e.venue ? ` · ${e.venue}` : ""}`}
            actions={<div className="flex flex-wrap items-center gap-2">
              <Badge>{e.status}</Badge>
              {can("activities:update") && NEXT[e.status].map((s) => (
                <button key={s} className={s === "cancelled" ? "btn-ghost text-red-600" : "btn-primary"} onClick={async () => {
                  if (s === "cancelled" && !confirm("Cancel this event? This cannot be undone.")) return;
                  if (await run(() => api.patch(`/events/${e.id}`, { status: s }), "Status updated")) refresh();
                }}>{NEXT_LABEL[s]}</button>))}
              {can("activities:update") && !["completed", "cancelled"].includes(e.status) && <button className="btn-ghost" onClick={() => setEdit(true)}>Edit</button>}
            </div>} />
          <Tabs tabs={[{ id: "overview", label: "Overview" }, { id: "participants", label: `Participants (${e.participant_count})` }, { id: "results", label: "Results" }, { id: "science", label: "Science projects" }]} value={tab} onChange={setTab} />
          {tab === "overview" && <Overview e={e} onChanged={refresh} />}
          {tab === "participants" && <Participants e={e} onChanged={refresh} />}
          {tab === "results" && <Results e={e} />}
          {tab === "science" && <Science e={e} />}
          {edit && <EventForm existing={e} onClose={() => setEdit(false)} onSaved={() => { setEdit(false); refresh(); }} />}
        </>
      )}</Loading>
    </>
  );
}

function Overview({ e, onChanged }: { e: EventDetailData; onChanged: () => void }) {
  const { can } = useAuth();
  const grades = useGrades();
  const gname = (id: number) => grades.data?.items.find((g) => g.id === id)?.name ?? String(id);
  const [add, setAdd] = useState(false);
  const canEdit = can("activities:update") && !["completed", "cancelled"].includes(e.status);
  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_2fr]">
      <div className="card space-y-2 text-sm">
        {e.description && <p className="whitespace-pre-wrap">{e.description}</p>}
        <p><span className="label inline">Starts</span> {fmtDateTime(e.start_at)}</p>
        <p><span className="label inline">Ends</span> {fmtDateTime(e.end_at)}</p>
        <p><span className="label inline">Register by</span> {fmtDate(e.registration_deadline)}</p>
        <p><span className="label inline">Eligible grades</span> {e.eligible_grade_ids?.length ? e.eligible_grade_ids.map(gname).join(", ") : "All grades"}</p>
      </div>
      <div className="card">
        <div className="mb-2 flex items-center justify-between">
          <h2 className="text-sm font-semibold">Races and games</h2>
          {canEdit && <button className="btn-ghost" onClick={() => setAdd(true)}><Plus className="mr-1 h-4 w-4" />Add</button>}
        </div>
        <DataTable rows={e.sport_items} rowKey={(i) => i.id} empty="No races or games added yet."
          columns={[{ header: "Sport", cell: (i) => i.sport }, { header: "Grade", cell: (i) => gname(i.grade_id) }, { header: "Category", cell: (i) => <Badge tone="neutral">{i.gender_category}</Badge> }, { header: "Capacity", cell: (i) => i.max_participants ?? "Open" }]} />
      </div>
      {add && <AddItem e={e} onClose={() => setAdd(false)} onSaved={() => { setAdd(false); onChanged(); }} />}
    </div>
  );
}

function AddItem({ e, onClose, onSaved }: { e: EventDetailData; onClose: () => void; onSaved: () => void }) {
  const run = useAction();
  const sports = useSports();
  const grades = useGrades();
  const [f, setF] = useState({ sport_id: "", grade_id: "", gender: "mixed", max: "" });
  const gopts = (grades.data?.items ?? []).filter((g) => !e.eligible_grade_ids?.length || e.eligible_grade_ids.includes(g.id));
  const submit = async (ev: React.FormEvent) => {
    ev.preventDefault();
    if (await run(() => api.post(`/events/${e.id}/sport-items`, { sport_id: Number(f.sport_id), grade_id: Number(f.grade_id), gender_category: f.gender, max_participants: f.max ? Number(f.max) : null }), "Added")) onSaved();
  };
  return (
    <Modal title="Add race or game" open onClose={onClose}>
      <form onSubmit={submit} className="space-y-3">
        <SelectInput label="Sport" value={f.sport_id} onChange={(v) => setF({ ...f, sport_id: v })} options={opts(sports.data?.items, (s) => String(s.id), (s) => s.name)} required />
        <SelectInput label="Grade" value={f.grade_id} onChange={(v) => setF({ ...f, grade_id: v })} options={opts(gopts, (g) => String(g.id), (g) => g.name)} required />
        <SelectInput label="Category" value={f.gender} onChange={(v) => setF({ ...f, gender: v })} options={["boys", "girls", "mixed"].map((v) => ({ value: v, label: v[0].toUpperCase() + v.slice(1) }))} required />
        <TextInput label="Capacity (optional)" type="number" value={f.max} onChange={(v) => setF({ ...f, max: v })} />
        <div className="flex justify-end gap-2"><button type="button" className="btn-ghost" onClick={onClose}>Cancel</button><button className="btn-primary">Add</button></div>
      </form>
    </Modal>
  );
}

function Participants({ e, onChanged }: { e: EventDetailData; onChanged: () => void }) {
  const { can } = useAuth();
  const q = useGet<{ items: Participant[] }>(["participants", e.id], `/events/${e.id}/participants`);
  const [reg, setReg] = useState(false);
  const qc = useQueryClient();
  const canReg = can("activities:register") && ["planned", "open"].includes(e.status);
  return (
    <div className="card">
      {canReg && <div className="mb-3 flex justify-end"><button className="btn-primary" onClick={() => setReg(true)}><Plus className="mr-1 h-4 w-4" />Register students</button></div>}
      <Loading q={q}>{(d) => (
        <DataTable rows={d.items} rowKey={(p) => p.id} empty="No participants registered."
          columns={[{ header: "Student", cell: (p) => p.name }, { header: "Class", cell: (p) => p.section }, { header: "Race / game", cell: (p) => p.sport ? `${p.sport} (${p.gender_category})` : "General" },
            { header: "Team", cell: (p) => p.team_name ?? "–" }, { header: "Consent", cell: (p) => p.parental_consent ? "Yes" : "No" }]} />
      )}</Loading>
      {reg && <Register e={e} onClose={() => setReg(false)} onDone={() => { setReg(false); qc.invalidateQueries({ queryKey: ["participants", e.id] }); onChanged(); }} />}
    </div>
  );
}

function Register({ e, onClose, onDone }: { e: EventDetailData; onClose: () => void; onDone: () => void }) {
  const run = useAction();
  const toast = useToast();
  const sections = useSectionOptions();
  const [section, setSection] = useState("");
  const students = useSectionStudents(section);
  const [item, setItem] = useState("");
  const [team, setTeam] = useState("");
  const [consent, setConsent] = useState(false);
  const [sel, setSel] = useState<string[]>([]);
  const chosen = e.sport_items.find((i) => i.id === item);
  const list = (students.data?.items ?? []).filter((s) => !chosen || chosen.gender_category === "mixed" || (s.gender ?? "").charAt(0).toLowerCase() === (chosen.gender_category === "boys" ? "m" : "f"));
  const submit = async (ev: React.FormEvent) => {
    ev.preventDefault();
    let msg = "";
    const ok = await run(async () => {
      const { data } = await api.post<{ registered: number; already_registered: number }>(`/events/${e.id}/register`, { enrollment_ids: sel, sport_item_id: item || null, team_name: team || null, parental_consent: consent });
      msg = `${data.registered} registered, ${data.already_registered} already registered`;
    }, "Registration complete");
    if (ok) { toast(msg); onDone(); }
  };
  return (
    <Modal title="Register students" open onClose={onClose} wide>
      <form onSubmit={submit} className="space-y-3">
        <SelectInput label="Race / game (optional)" value={item} onChange={(v) => { setItem(v); setSel([]); }} placeholder="General participation" options={e.sport_items.map((i) => ({ value: i.id, label: `${i.sport} · ${i.gender_category}` }))} />
        <SelectInput label="Class" value={section} onChange={(v) => { setSection(v); setSel([]); }} options={sections} required />
        <CheckList label="Students" items={list.map((s) => ({ value: s.enrollment_id, label: s.name }))} selected={sel} onChange={setSel} empty={section ? "No matching students." : "Choose a class first."} />
        <TextInput label="Team name (optional)" value={team} onChange={setTeam} />
        <Checkbox label="Parental consent obtained" checked={consent} onChange={setConsent} />
        <div className="flex justify-end gap-2"><button type="button" className="btn-ghost" onClick={onClose}>Cancel</button><button className="btn-primary" disabled={sel.length === 0}>Register {sel.length || ""}</button></div>
      </form>
    </Modal>
  );
}

function Results({ e }: { e: EventDetailData }) {
  const { can } = useAuth();
  const qc = useQueryClient();
  const run = useAction();
  const parts = useGet<{ items: Participant[] }>(["participants", e.id], `/events/${e.id}/participants`);
  const board = useGet<Board>(["leaderboard", e.id], `/events/${e.id}/leaderboard`);
  const [edits, setEdits] = useState<Record<string, { pos: string; score: string }>>({});
  useEffect(() => setEdits({}), [parts.data]);
  const canEnter = can("activities:update") && ["ongoing", "completed"].includes(e.status);
  const save = async () => {
    const items = Object.entries(edits).map(([participant_id, v]) => ({ participant_id, result_position: v.pos ? Number(v.pos) : null, score: v.score ? Number(v.score) : null }));
    if (items.length === 0) return;
    if (await run(async () => { await api.put(`/events/${e.id}/results`, { items }); }, "Results saved")) {
      qc.invalidateQueries({ queryKey: ["participants", e.id] }); qc.invalidateQueries({ queryKey: ["leaderboard", e.id] });
    }
  };
  const set = (p: Participant, k: "pos" | "score", v: string) => setEdits({ ...edits, [p.id]: { pos: edits[p.id]?.pos ?? String(p.result_position ?? ""), score: edits[p.id]?.score ?? String(p.score ?? ""), [k]: v } });
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <div className="card">
        <h2 className="mb-2 text-sm font-semibold">Leaderboard</h2>
        <Loading q={board}>{(b) => b.categories.length === 0 ? <p className="text-sm text-ink-faint">No results recorded yet.</p> : (
          <div className="space-y-4">
            {b.categories.map((c) => (
              <div key={String(c.sport_item_id)}>
                <div className="mb-1 text-sm font-medium">{c.sport ?? "General"} {c.gender_category && <Badge tone="neutral">{c.gender_category}</Badge>}</div>
                <ol className="text-sm">{c.winners.map((w) => <li key={w.position + w.name} className="flex justify-between border-t border-black/5 py-1"><span>{w.position}. {w.name} <span className="text-xs text-ink-faint">{w.section}{w.team_name ? ` · ${w.team_name}` : ""}</span></span><span>{w.score ?? ""}</span></li>)}</ol>
              </div>
            ))}
          </div>
        )}</Loading>
      </div>
      <div className="card">
        <div className="mb-2 flex items-center justify-between">
          <h2 className="text-sm font-semibold">{canEnter ? "Enter results" : "Participants"}</h2>
          {canEnter && <button className="btn-primary" disabled={Object.keys(edits).length === 0} onClick={save}>Save results</button>}
        </div>
        {!canEnter && can("activities:update") && <p className="mb-2 text-xs text-ink-faint">Results can be entered once the event has started.</p>}
        <Loading q={parts}>{(d) => (
          <DataTable rows={d.items} rowKey={(p) => p.id} empty="No participants."
            columns={[
              { header: "Student", cell: (p) => <>{p.name}<div className="text-xs text-ink-faint">{p.sport ?? "General"}</div></> },
              { header: "Position", cell: (p) => canEnter ? <input className="input !w-20" type="number" min={1} value={edits[p.id]?.pos ?? String(p.result_position ?? "")} onChange={(ev) => set(p, "pos", ev.target.value)} /> : (p.result_position ?? "–") },
              { header: "Score", cell: (p) => canEnter ? <input className="input !w-24" type="number" step="any" value={edits[p.id]?.score ?? String(p.score ?? "")} onChange={(ev) => set(p, "score", ev.target.value)} /> : (p.score ?? "–") },
            ]} />
        )}</Loading>
      </div>
    </div>
  );
}

function Science({ e }: { e: EventDetailData }) {
  const { can } = useAuth();
  const qc = useQueryClient();
  const q = useGet<{ items: Project[] }>(["projects", e.id], `/events/${e.id}/science-projects`);
  const [create, setCreate] = useState(false);
  const [edit, setEdit] = useState<Project | null>(null);
  const refresh = () => qc.invalidateQueries({ queryKey: ["projects", e.id] });
  return (
    <div className="card">
      {can("activities:register") && ["planned", "open"].includes(e.status) && <div className="mb-3 flex justify-end"><button className="btn-primary" onClick={() => setCreate(true)}><Plus className="mr-1 h-4 w-4" />Register project</button></div>}
      <Loading q={q}>{(d) => (
        <DataTable rows={d.items} rowKey={(p) => p.id} empty="No science projects registered."
          columns={[
            { header: "Project", cell: (p) => <>{p.title}<div className="text-xs text-ink-faint">{p.category.replace(/_/g, " ")}</div></> },
            { header: "Team", cell: (p) => p.members.map((m) => m.name).join(", ") },
            { header: "Score", cell: (p) => p.score ?? "–" }, { header: "Award", cell: (p) => p.award ?? "–" },
            { header: "", cell: (p) => can("activities:update") ? <button className="btn-ghost !py-1" onClick={() => setEdit(p)}>Score</button> : null },
          ]} />
      )}</Loading>
      {create && <ProjectForm e={e} onClose={() => setCreate(false)} onSaved={() => { setCreate(false); refresh(); }} />}
      {edit && <ProjectScore p={edit} onClose={() => setEdit(null)} onSaved={() => { setEdit(null); refresh(); }} />}
    </div>
  );
}

function ProjectForm({ e, onClose, onSaved }: { e: EventDetailData; onClose: () => void; onSaved: () => void }) {
  const run = useAction();
  const sections = useSectionOptions();
  const [section, setSection] = useState("");
  const students = useSectionStudents(section);
  const [f, setF] = useState({ title: "", description: "", category: "working_model", media_url: "" });
  const [sel, setSel] = useState<string[]>([]);
  const submit = async (ev: React.FormEvent) => {
    ev.preventDefault();
    if (await run(() => api.post(`/events/${e.id}/science-projects`, { title: f.title, description: f.description || null, category: f.category, media_url: f.media_url || null, enrollment_ids: sel }), "Project registered")) onSaved();
  };
  return (
    <Modal title="Register science project" open onClose={onClose}>
      <form onSubmit={submit} className="space-y-3">
        <TextInput label="Title" value={f.title} onChange={(v) => setF({ ...f, title: v })} required />
        <SelectInput label="Category" value={f.category} onChange={(v) => setF({ ...f, category: v })} required options={["working_model", "still_model", "experiment", "chart", "other"].map((v) => ({ value: v, label: v.replace(/_/g, " ") }))} />
        <TextArea label="Description" value={f.description} onChange={(v) => setF({ ...f, description: v })} />
        <SelectInput label="Class" value={section} onChange={(v) => { setSection(v); setSel([]); }} options={sections} />
        <CheckList label="Team members (up to 6)" items={(students.data?.items ?? []).map((s) => ({ value: s.enrollment_id, label: s.name }))} selected={sel} onChange={(v) => setSel(v.slice(0, 6))} empty="Choose a class first." />
        <TextInput label="Photo or video link (optional)" value={f.media_url} onChange={(v) => setF({ ...f, media_url: v })} type="url" />
        <div className="flex justify-end gap-2"><button type="button" className="btn-ghost" onClick={onClose}>Cancel</button><button className="btn-primary" disabled={sel.length === 0}>Register</button></div>
      </form>
    </Modal>
  );
}

function ProjectScore({ p, onClose, onSaved }: { p: Project; onClose: () => void; onSaved: () => void }) {
  const run = useAction();
  const [f, setF] = useState({ score: String(p.score ?? ""), award: p.award ?? "" });
  const submit = async (ev: React.FormEvent) => {
    ev.preventDefault();
    if (await run(() => api.patch(`/science-projects/${p.id}`, { score: f.score ? Number(f.score) : null, award: f.award || null }), "Saved")) onSaved();
  };
  return (
    <Modal title={`Score: ${p.title}`} open onClose={onClose}>
      <form onSubmit={submit} className="space-y-3">
        <TextInput label="Score" type="number" value={f.score} onChange={(v) => setF({ ...f, score: v })} />
        <TextInput label="Award" value={f.award} onChange={(v) => setF({ ...f, award: v })} />
        <div className="flex justify-end gap-2"><button type="button" className="btn-ghost" onClick={onClose}>Cancel</button><button className="btn-primary">Save</button></div>
      </form>
    </Modal>
  );
}
