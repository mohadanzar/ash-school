import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { useNavigate } from "react-router-dom";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { PageHeader } from "@/components/ui";
import { Badge, DataTable, Loading, Modal, Pager, SelectInput, TextArea, TextInput, fmtDate, opts, useAction, useGet, usePaged } from "@/components/kit";
import { CheckList, fmtDateTime, toIso, toLocalInput, useGrades } from "../communication/lib";
import { useCategories } from "./lib";

export interface ActivityEvent {
  id: string; category_id: number; event_type: string; title: string; description: string | null; start_at: string | null; end_at: string | null;
  venue: string | null; eligible_grade_ids: number[] | null; coordinator_id: string | null; registration_deadline: string | null; status: string;
}
export const STATUSES = ["planned", "open", "ongoing", "completed", "cancelled"];
const TYPE_HINTS = ["sports_day", "science_day", "competition", "cultural", "field_trip", "workshop"];

export default function Events() {
  const { can } = useAuth();
  const nav = useNavigate();
  const qc = useQueryClient();
  const [status, setStatus] = useState("");
  const [category, setCategory] = useState("");
  const [type, setType] = useState("");
  const cats = useCategories();
  const list = usePaged<ActivityEvent>("events", "/events", { status, category_id: category, type });
  const [create, setCreate] = useState(false);
  return (
    <>
      <PageHeader title="Sports and events" subtitle="Sports day, science day, competitions and more"
        actions={can("activities:create") ? <button className="btn-primary" onClick={() => setCreate(true)}><Plus className="mr-1 h-4 w-4" />New event</button> : undefined} />
      <div className="mb-4 flex flex-wrap gap-3">
        <div className="w-40"><SelectInput label="Status" value={status} placeholder="All" onChange={(v) => { setStatus(v); list.setPage(1); }} options={STATUSES.map((s) => ({ value: s, label: s[0].toUpperCase() + s.slice(1) }))} /></div>
        <div className="w-48"><SelectInput label="Category" value={category} placeholder="All" onChange={(v) => { setCategory(v); list.setPage(1); }} options={opts(cats.data?.items, (c) => String(c.id), (c) => c.name)} /></div>
        <div className="w-44"><SelectInput label="Type" value={type} placeholder="All" onChange={(v) => { setType(v); list.setPage(1); }} options={TYPE_HINTS.map((t) => ({ value: t, label: t.replace(/_/g, " ") }))} /></div>
      </div>
      <div className="card">
        <Loading q={list}>{(d) => (
          <>
            <DataTable rows={d.items} rowKey={(e) => e.id} onRowClick={(e) => nav(`/events/${e.id}`)} empty="No events found."
              columns={[
                { header: "Event", cell: (e) => <span className="font-medium">{e.title}</span> },
                { header: "Type", cell: (e) => e.event_type.replace(/_/g, " ") },
                { header: "When", cell: (e) => fmtDateTime(e.start_at) },
                { header: "Venue", cell: (e) => e.venue ?? "–" },
                { header: "Register by", cell: (e) => fmtDate(e.registration_deadline) },
                { header: "Status", cell: (e) => <Badge>{e.status}</Badge> },
              ]} />
            <Pager page={d.page} pageSize={d.page_size} total={d.total} onPage={list.setPage} />
          </>
        )}</Loading>
      </div>
      {create && <EventForm existing={null} onClose={() => setCreate(false)} onSaved={(id) => { setCreate(false); qc.invalidateQueries({ queryKey: ["events"] }); if (id) nav(`/events/${id}`); }} />}
    </>
  );
}

export function EventForm({ existing, onClose, onSaved }: { existing: ActivityEvent | null; onClose: () => void; onSaved: (id?: string) => void }) {
  const run = useAction();
  const cats = useCategories();
  const grades = useGrades();
  const teachers = useGet<{ items: { id: string; first_name: string; last_name: string }[] }>(["teachers-pick"], "/teachers", { page_size: 100 });
  const [f, setF] = useState({
    category_id: String(existing?.category_id ?? ""), event_type: existing?.event_type ?? "", title: existing?.title ?? "", description: existing?.description ?? "",
    start_at: toLocalInput(existing?.start_at), end_at: toLocalInput(existing?.end_at), venue: existing?.venue ?? "",
    grades: (existing?.eligible_grade_ids ?? []).map(String), coordinator_id: existing?.coordinator_id ?? "", deadline: existing?.registration_deadline ?? "",
  });
  const set = (k: keyof typeof f) => (v: string) => setF({ ...f, [k]: v });
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    let id: string | undefined;
    const shared = {
      title: f.title, description: f.description || null, start_at: toIso(f.start_at), end_at: toIso(f.end_at), venue: f.venue || null,
      eligible_grade_ids: f.grades.length ? f.grades.map(Number) : null, coordinator_id: f.coordinator_id || null, registration_deadline: f.deadline || null,
    };
    const ok = await run(async () => {
      if (existing) { await api.patch(`/events/${existing.id}`, shared); id = existing.id; }
      else id = (await api.post<ActivityEvent>("/events", { ...shared, category_id: Number(f.category_id), event_type: f.event_type })).data.id;
    }, "Saved");
    if (ok) onSaved(id);
  };
  return (
    <Modal title={existing ? "Edit event" : "New event"} open onClose={onClose} wide>
      <form onSubmit={submit} className="space-y-3">
        <TextInput label="Title" value={f.title} onChange={set("title")} required />
        {!existing && (
          <div className="grid gap-3 sm:grid-cols-2">
            <SelectInput label="Category" value={f.category_id} onChange={set("category_id")} options={opts(cats.data?.items, (c) => String(c.id), (c) => c.name)} required />
            <div>
              <TextInput label="Event type" value={f.event_type} onChange={(v) => set("event_type")(v.toLowerCase().replace(/\s+/g, "_"))} required hint="e.g. sports_day, science_day" />
            </div>
          </div>
        )}
        <TextArea label="Description" value={f.description} onChange={set("description")} />
        <div className="grid gap-3 sm:grid-cols-2">
          <TextInput label="Starts" type="datetime-local" value={f.start_at} onChange={set("start_at")} />
          <TextInput label="Ends" type="datetime-local" value={f.end_at} onChange={set("end_at")} />
          <TextInput label="Venue" value={f.venue} onChange={set("venue")} />
          <TextInput label="Registration deadline" type="date" value={f.deadline} onChange={set("deadline")} />
        </div>
        <CheckList label="Eligible grades (none selected = all grades)" items={opts(grades.data?.items, (g) => String(g.id), (g) => g.name)} selected={f.grades} onChange={(v) => setF({ ...f, grades: v })} />
        <SelectInput label="Coordinator" value={f.coordinator_id} onChange={set("coordinator_id")} placeholder="None" options={(teachers.data?.items ?? []).map((t) => ({ value: t.id, label: `${t.first_name} ${t.last_name}` }))} />
        <div className="flex justify-end gap-2"><button type="button" className="btn-ghost" onClick={onClose}>Cancel</button><button className="btn-primary">{existing ? "Save changes" : "Create event"}</button></div>
      </form>
    </Modal>
  );
}
