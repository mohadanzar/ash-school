import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { PageHeader } from "@/components/ui";
import { Badge, Checkbox, DataTable, Loading, Modal, SelectInput, Tabs, TextArea, TextInput, fmtDate, today, useAction, useGet } from "@/components/kit";
import { fmtDateTime, sectionLabel, toIso, toLocalInput, useAllSections, useGrades } from "./lib";

interface Holiday { id: string; name: string; start_date: string; end_date: string; holiday_type: string; description: string | null }
interface CalItem { type: string; id: string; title: string; start: string; end: string | null; event_type?: string; location?: string | null }
const HTYPES = ["school", "public", "weather", "other"].map((v) => ({ value: v, label: v[0].toUpperCase() + v.slice(1) }));

export default function HolidaysEvents() {
  const { can } = useAuth();
  const [tab, setTab] = useState(can("holidays:create") ? "holidays" : "events");
  const tabs = [...(can("holidays:create") ? [{ id: "holidays", label: "Holidays" }] : []), ...(can("calendar:manage") ? [{ id: "events", label: "Calendar events" }] : [])];
  return (
    <>
      <PageHeader title="Holidays and events" subtitle="Manage what appears on the school calendar" />
      <Tabs tabs={tabs} value={tab} onChange={setTab} />
      {tab === "holidays" ? <Holidays /> : <Events />}
    </>
  );
}

function Holidays() {
  const { can } = useAuth();
  const canUpdate = can("holidays:update");
  const qc = useQueryClient();
  const run = useAction();
  const q = useGet<{ items: Holiday[] }>(["holidays"], "/holidays");
  const [form, setForm] = useState<Holiday | "new" | null>(null);
  const refresh = () => { qc.invalidateQueries({ queryKey: ["holidays"] }); qc.invalidateQueries({ queryKey: ["calendar"] }); };
  return (
    <>
      <div className="mb-3 flex justify-end"><button className="btn-primary" onClick={() => setForm("new")}><Plus className="mr-1 h-4 w-4" />Add holiday</button></div>
      <div className="card">
        <Loading q={q}>{(d) => (
          <DataTable rows={d.items} rowKey={(h) => h.id} empty="No holidays this academic year."
            columns={[
              { header: "Name", cell: (h) => h.name },
              { header: "From", cell: (h) => fmtDate(h.start_date) },
              { header: "To", cell: (h) => fmtDate(h.end_date) },
              { header: "Type", cell: (h) => <Badge tone="neutral">{h.holiday_type}</Badge> },
              { header: "", cell: (h) => (
                <div className="flex gap-1">
                  {canUpdate && <button className="btn-ghost !py-1" onClick={() => setForm(h)}>Edit</button>}
                  {canUpdate && <button className="btn-ghost !py-1 text-red-600" onClick={async () => { if (confirm(`Delete ${h.name}?`) && await run(() => api.delete(`/holidays/${h.id}`), "Deleted")) refresh(); }}>Delete</button>}
                </div>) },
            ]} />
        )}</Loading>
      </div>
      {form && <HolidayForm existing={form === "new" ? null : form} onClose={() => setForm(null)} onSaved={() => { setForm(null); refresh(); }} />}
    </>
  );
}

function HolidayForm({ existing, onClose, onSaved }: { existing: Holiday | null; onClose: () => void; onSaved: () => void }) {
  const run = useAction();
  const [f, setF] = useState({ name: existing?.name ?? "", start_date: existing?.start_date ?? today(), end_date: existing?.end_date ?? today(), holiday_type: existing?.holiday_type ?? "school", description: existing?.description ?? "" });
  const [announce, setAnnounce] = useState(true);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const body = { ...f, description: f.description || null };
    const ok = await run(async () => { if (existing) await api.patch(`/holidays/${existing.id}`, body); else await api.post("/holidays", { ...body, announce }); }, "Saved");
    if (ok) onSaved();
  };
  return (
    <Modal title={existing ? "Edit holiday" : "Add holiday"} open onClose={onClose}>
      <form onSubmit={submit} className="space-y-3">
        <TextInput label="Name" value={f.name} onChange={(v) => setF({ ...f, name: v })} required />
        <div className="grid grid-cols-2 gap-3">
          <TextInput label="Start date" type="date" value={f.start_date} onChange={(v) => setF({ ...f, start_date: v })} required />
          <TextInput label="End date" type="date" value={f.end_date} onChange={(v) => setF({ ...f, end_date: v })} required />
        </div>
        <SelectInput label="Type" value={f.holiday_type} onChange={(v) => setF({ ...f, holiday_type: v })} options={HTYPES} required />
        <TextArea label="Description" value={f.description} onChange={(v) => setF({ ...f, description: v })} />
        {!existing && <Checkbox label="Announce to everyone" checked={announce} onChange={setAnnounce} />}
        <div className="flex justify-end gap-2"><button type="button" className="btn-ghost" onClick={onClose}>Cancel</button><button className="btn-primary">Save</button></div>
      </form>
    </Modal>
  );
}

function Events() {
  const qc = useQueryClient();
  const run = useAction();
  const [month, setMonth] = useState(() => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`; });
  const from = `${month}-01`;
  const to = (() => { const [y, m] = month.split("-").map(Number); return `${month}-${String(new Date(y, m, 0).getDate()).padStart(2, "0")}`; })();
  const q = useGet<{ items: CalItem[] }>(["calendar", from, "manage"], "/calendar", { from, to });
  const [form, setForm] = useState<CalItem | "new" | null>(null);
  const refresh = () => qc.invalidateQueries({ queryKey: ["calendar"] });
  return (
    <>
      <div className="mb-3 flex flex-wrap items-end justify-between gap-3">
        <div className="w-44"><TextInput label="Month" type="month" value={month} onChange={setMonth} /></div>
        <button className="btn-primary" onClick={() => setForm("new")}><Plus className="mr-1 h-4 w-4" />Add event</button>
      </div>
      <div className="card">
        <Loading q={q}>{(d) => (
          <DataTable rows={d.items.filter((i) => i.type === "event")} rowKey={(e) => e.id} empty="No calendar events this month."
            columns={[
              { header: "Title", cell: (e) => e.title },
              { header: "Type", cell: (e) => e.event_type ?? "" },
              { header: "When", cell: (e) => fmtDateTime(e.start) },
              { header: "Where", cell: (e) => e.location ?? "–" },
              { header: "", cell: (e) => (
                <div className="flex gap-1">
                  <button className="btn-ghost !py-1" onClick={() => setForm(e)}>Edit</button>
                  <button className="btn-ghost !py-1 text-red-600" onClick={async () => { if (confirm(`Delete ${e.title}?`) && await run(() => api.delete(`/calendar/events/${e.id}`), "Deleted")) refresh(); }}>Delete</button>
                </div>) },
            ]} />
        )}</Loading>
      </div>
      {form && <EventForm existing={form === "new" ? null : form} onClose={() => setForm(null)} onSaved={() => { setForm(null); refresh(); }} />}
    </>
  );
}

function EventForm({ existing, onClose, onSaved }: { existing: CalItem | null; onClose: () => void; onSaved: () => void }) {
  const run = useAction();
  const grades = useGrades(!existing);
  const sections = useAllSections(!existing);
  const [f, setF] = useState({
    title: existing?.title ?? "", description: "", event_type: existing?.event_type ?? "general", start_at: toLocalInput(existing?.start), end_at: toLocalInput(existing?.end),
    location: existing?.location ?? "", audience_type: "all", grade_id: "", section_id: "",
  });
  const set = (k: keyof typeof f) => (v: string) => setF({ ...f, [k]: v });
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const ok = await run(async () => {
      if (existing) {
        await api.patch(`/calendar/events/${existing.id}`, {
          title: f.title, event_type: f.event_type, start_at: toIso(f.start_at), end_at: toIso(f.end_at), location: f.location || null,
          ...(f.description ? { description: f.description } : {}),
        });
      } else {
        await api.post("/calendar/events", {
          title: f.title, description: f.description || null, event_type: f.event_type, start_at: toIso(f.start_at), end_at: toIso(f.end_at),
          location: f.location || null, audience_type: f.audience_type,
          grade_id: f.audience_type === "grade" ? Number(f.grade_id) : null, section_id: f.audience_type === "section" ? f.section_id : null,
        });
      }
    }, "Saved");
    if (ok) onSaved();
  };
  return (
    <Modal title={existing ? "Edit event" : "Add event"} open onClose={onClose}>
      <form onSubmit={submit} className="space-y-3">
        <TextInput label="Title" value={f.title} onChange={set("title")} required />
        <TextInput label="Type" value={f.event_type} onChange={set("event_type")} hint="e.g. general, meeting, cultural" />
        <div className="grid grid-cols-2 gap-3">
          <TextInput label="Starts" type="datetime-local" value={f.start_at} onChange={set("start_at")} required />
          <TextInput label="Ends (optional)" type="datetime-local" value={f.end_at} onChange={set("end_at")} />
        </div>
        <TextInput label="Location" value={f.location} onChange={set("location")} />
        <TextArea label={existing ? "Description (leave blank to keep)" : "Description"} value={f.description} onChange={set("description")} />
        {!existing && <SelectInput label="Audience" value={f.audience_type} onChange={set("audience_type")} required
          options={[["all", "Everyone"], ["staff", "Staff"], ["parents", "Parents"], ["grade", "A grade"], ["section", "A section"]].map(([value, label]) => ({ value, label }))} />}
        {!existing && f.audience_type === "grade" && <SelectInput label="Grade" value={f.grade_id} onChange={set("grade_id")} options={(grades.data?.items ?? []).map((g) => ({ value: String(g.id), label: g.name }))} required />}
        {!existing && f.audience_type === "section" && <SelectInput label="Section" value={f.section_id} onChange={set("section_id")} options={(sections.data?.items ?? []).map((s) => ({ value: s.id, label: sectionLabel(s) }))} required />}
        <div className="flex justify-end gap-2"><button type="button" className="btn-ghost" onClick={onClose}>Cancel</button><button className="btn-primary">Save</button></div>
      </form>
    </Modal>
  );
}
