import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Megaphone, Paperclip, Plus } from "lucide-react";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { PageHeader, Section } from "@/components/ui";
import { Badge, Checkbox, DataTable, Loading, Modal, Pager, SelectInput, TextArea, TextInput, useAction, useGet, usePaged } from "@/components/kit";
import { CheckList, fmtDateTime, sectionLabel, toIso, toLocalInput, useAllSections, useGrades } from "./lib";

interface Announcement {
  id: string; title: string; body: string; category: string; priority: string; audience_type: string;
  attachment_url: string | null; publish_at: string | null; expires_at: string | null; status: string;
  published_at: string | null; grade_ids: number[]; section_ids: string[]; is_read?: boolean;
}
const CATEGORIES = ["general", "academic", "event", "holiday", "fee", "emergency", "sports", "exam"];
const PRIORITIES = ["low", "normal", "high", "urgent"];
const AUDIENCES = [["all", "Everyone"], ["staff", "Staff"], ["parents", "Parents"], ["grade", "Specific grades"], ["section", "Specific sections"]];
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
const catOpts = CATEGORIES.map((c) => ({ value: c, label: cap(c) }));

export default function Announcements() {
  const { can } = useAuth();
  const staff = can("announcements:create");
  const qc = useQueryClient();
  const run = useAction();
  const [category, setCategory] = useState("");
  const [status, setStatus] = useState("");
  const list = usePaged<Announcement>("announcements", "/announcements", { category, status: staff ? status : "" });
  const [open, setOpen] = useState<string | null>(null);
  const [form, setForm] = useState<Announcement | "new" | null>(null);
  const [pub, setPub] = useState<Announcement | null>(null);
  const [stats, setStats] = useState<Announcement | null>(null);
  const refresh = () => qc.invalidateQueries({ queryKey: ["announcements"] });

  const toggle = async (a: Announcement) => {
    setOpen(open === a.id ? null : a.id);
    if (a.status === "published" && !a.is_read) {
      try { await api.post(`/announcements/${a.id}/read`); refresh(); } catch { /* read tracking is best effort */ }
    }
  };

  return (
    <>
      <PageHeader title="Announcements" subtitle={staff ? "Create, schedule and track school announcements" : "News from the school"}
        actions={staff && can("announcements:create") ? <button className="btn-primary" onClick={() => setForm("new")}><Plus className="mr-1 h-4 w-4" />New announcement</button> : undefined} />
      <div className="mb-4 flex flex-wrap gap-3">
        <div className="w-44"><SelectInput label="Category" value={category} onChange={(v) => { setCategory(v); list.setPage(1); }} options={catOpts} placeholder="All" /></div>
        {staff && <div className="w-44"><SelectInput label="Status" value={status} onChange={(v) => { setStatus(v); list.setPage(1); }} placeholder="All"
          options={["draft", "scheduled", "published", "archived"].map((s) => ({ value: s, label: cap(s) }))} /></div>}
      </div>
      <Loading q={list}>{(d) => d.items.length === 0 ? <div className="card text-center text-sm text-ink-faint">No announcements.</div> : (
        <div className="space-y-3">
          {d.items.map((a) => (
            <div key={a.id} className="card">
              <button className="flex w-full items-start gap-3 text-left" onClick={() => toggle(a)}>
                <Megaphone className="mt-1 h-4 w-4 shrink-0 text-brand-600" />
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className={a.status === "published" && a.is_read === false ? "font-semibold" : "font-medium"}>{a.title}</span>
                    {a.status === "published" && a.is_read === false && <span className="rounded-full bg-brand-600 px-2 py-0.5 text-[10px] text-white">New</span>}
                    <Badge tone="neutral">{a.category}</Badge>
                    {(a.priority === "high" || a.priority === "urgent") && <Badge tone={a.priority === "urgent" ? "bad" : "warn"}>{a.priority}</Badge>}
                    {staff && <Badge>{a.status}</Badge>}
                  </div>
                  <p className="mt-1 text-xs text-ink-faint">
                    {a.status === "scheduled" ? `Scheduled ${fmtDateTime(a.publish_at)}` : fmtDateTime(a.published_at ?? a.publish_at)}
                    {staff && ` · Audience: ${a.audience_type}`}
                  </p>
                  {open !== a.id && <p className="mt-1 line-clamp-2 text-sm text-ink-soft">{a.body}</p>}
                </div>
              </button>
              {open === a.id && (
                <div className="mt-3 border-t border-black/5 pt-3 text-sm">
                  <p className="whitespace-pre-wrap">{a.body}</p>
                  {a.attachment_url && <a className="mt-2 inline-flex items-center gap-1 text-brand-600 underline" href={a.attachment_url} target="_blank" rel="noreferrer"><Paperclip className="h-3 w-3" />Attachment</a>}
                  {a.expires_at && <p className="mt-2 text-xs text-ink-faint">Expires {fmtDateTime(a.expires_at)}</p>}
                  {staff && (
                    <div className="mt-3 flex flex-wrap gap-2">
                      {(a.status === "draft" || a.status === "scheduled") && can("announcements:update") && <button className="btn-ghost" onClick={() => setForm(a)}>Edit</button>}
                      {(a.status === "draft" || a.status === "scheduled") && can("announcements:publish") && <button className="btn-primary" onClick={() => setPub(a)}>{a.status === "scheduled" ? "Publish / reschedule" : "Publish or schedule"}</button>}
                      {a.status === "published" && can("announcements:read") && <button className="btn-ghost" onClick={() => setStats(a)}>Read stats</button>}
                      {a.status !== "archived" && can("announcements:update") && (
                        <button className="btn-ghost text-red-600" onClick={async () => {
                          if (!confirm("Archive this announcement?")) return;
                          if (await run(() => api.delete(`/announcements/${a.id}`), "Archived")) refresh();
                        }}>Archive</button>
                      )}
                    </div>
                  )}
                </div>
              )}
            </div>
          ))}
          <Pager page={d.page} pageSize={d.page_size} total={d.total} onPage={list.setPage} />
        </div>
      )}</Loading>
      {form && <AnnouncementForm existing={form === "new" ? null : form} onClose={() => setForm(null)} onSaved={() => { setForm(null); refresh(); }} />}
      {pub && <PublishModal a={pub} onClose={() => setPub(null)} onDone={() => { setPub(null); refresh(); }} />}
      {stats && <StatsModal a={stats} onClose={() => setStats(null)} />}
    </>
  );
}

function AnnouncementForm({ existing, onClose, onSaved }: { existing: Announcement | null; onClose: () => void; onSaved: () => void }) {
  const { can } = useAuth();
  const run = useAction();
  const grades = useGrades();
  const sections = useAllSections();
  const [f, setF] = useState({
    title: existing?.title ?? "", body: existing?.body ?? "", category: existing?.category ?? "general", priority: existing?.priority ?? "normal",
    audience_type: existing?.audience_type ?? "all", grade_ids: (existing?.grade_ids ?? []).map(String), section_ids: existing?.section_ids ?? [],
    attachment_url: existing?.attachment_url ?? "", publish_at: toLocalInput(existing?.publish_at), expires_at: toLocalInput(existing?.expires_at),
  });
  const [publishNow, setPublishNow] = useState(false);
  const set = (k: keyof typeof f) => (v: string) => setF({ ...f, [k]: v });

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const common = {
      title: f.title, body: f.body, category: f.category, priority: f.priority,
      attachment_url: f.attachment_url || null, publish_at: toIso(f.publish_at), expires_at: toIso(f.expires_at),
    };
    const ok = await run(async () => {
      if (existing) { await api.patch(`/announcements/${existing.id}`, common); return; }
      const { data } = await api.post<Announcement>("/announcements", {
        ...common, audience_type: f.audience_type,
        grade_ids: f.audience_type === "grade" ? f.grade_ids.map(Number) : [],
        section_ids: f.audience_type === "section" ? f.section_ids : [],
      });
      if (publishNow) await api.post(`/announcements/${data.id}/publish`, { publish_at: null });
    }, publishNow && !existing ? "Published" : "Saved");
    if (ok) onSaved();
  };

  return (
    <Modal title={existing ? "Edit announcement" : "New announcement"} open onClose={onClose} wide>
      <form onSubmit={submit} className="space-y-3">
        <TextInput label="Title" value={f.title} onChange={set("title")} required />
        <TextArea label="Message" value={f.body} onChange={set("body")} rows={5} />
        <div className="grid gap-3 sm:grid-cols-2">
          <SelectInput label="Category" value={f.category} onChange={set("category")} options={catOpts} required />
          <SelectInput label="Priority" value={f.priority} onChange={set("priority")} options={PRIORITIES.map((p) => ({ value: p, label: cap(p) }))} required />
        </div>
        {!existing && <SelectInput label="Audience" value={f.audience_type} onChange={set("audience_type")} options={AUDIENCES.map(([value, label]) => ({ value, label }))} required />}
        {!existing && f.audience_type === "grade" && (
          <CheckList label="Grades" items={(grades.data?.items ?? []).map((g) => ({ value: String(g.id), label: g.name }))} selected={f.grade_ids} onChange={(v) => setF({ ...f, grade_ids: v })} />
        )}
        {!existing && f.audience_type === "section" && (
          <CheckList label="Sections" items={(sections.data?.items ?? []).map((s) => ({ value: s.id, label: sectionLabel(s) }))} selected={f.section_ids} onChange={(v) => setF({ ...f, section_ids: v })} />
        )}
        <TextInput label="Attachment link (optional)" value={f.attachment_url} onChange={set("attachment_url")} type="url" />
        <div className="grid gap-3 sm:grid-cols-2">
          <TextInput label="Publish at (optional)" type="datetime-local" value={f.publish_at} onChange={set("publish_at")} hint="Used when you publish later" />
          <TextInput label="Expires at (optional)" type="datetime-local" value={f.expires_at} onChange={set("expires_at")} />
        </div>
        {!existing && can("announcements:publish") && <Checkbox label="Publish immediately after saving" checked={publishNow} onChange={setPublishNow} />}
        <div className="flex justify-end gap-2 pt-2">
          <button type="button" className="btn-ghost" onClick={onClose}>Cancel</button>
          <button className="btn-primary">{existing ? "Save changes" : publishNow ? "Save and publish" : "Save draft"}</button>
        </div>
      </form>
    </Modal>
  );
}

function PublishModal({ a, onClose, onDone }: { a: Announcement; onClose: () => void; onDone: () => void }) {
  const run = useAction();
  const [at, setAt] = useState(toLocalInput(a.publish_at));
  const go = async () => {
    const ok = await run(async () => { await api.post(`/announcements/${a.id}/publish`, { publish_at: toIso(at) }); }, at && new Date(at) > new Date() ? "Scheduled" : "Published");
    if (ok) onDone();
  };
  return (
    <Modal title={`Publish "${a.title}"`} open onClose={onClose}>
      <p className="mb-3 text-sm text-ink-soft">Leave the time empty to publish now, or choose a future time to schedule it. Published announcements cannot be edited.</p>
      <TextInput label="Publish at" type="datetime-local" value={at} onChange={setAt} />
      <div className="mt-4 flex justify-end gap-2">
        <button className="btn-ghost" onClick={onClose}>Cancel</button>
        <button className="btn-primary" onClick={go}>{at && new Date(at) > new Date() ? "Schedule" : "Publish now"}</button>
      </div>
    </Modal>
  );
}

function StatsModal({ a, onClose }: { a: Announcement; onClose: () => void }) {
  const q = useGet<{ audience_users: number; email_only_recipients: number; read: number; unread: number }>(["ann-stats", a.id], `/announcements/${a.id}/stats`);
  return (
    <Modal title={`Read stats: ${a.title}`} open onClose={onClose}>
      <Loading q={q}>{(s) => (
        <Section title="Audience">
          <DataTable rowKey={(r) => r[0]} rows={[["Users in audience", s.audience_users], ["Read", s.read], ["Unread", s.unread], ["Email-only recipients (no login)", s.email_only_recipients]] as [string, number][]}
            columns={[{ header: "Measure", cell: (r) => r[0] }, { header: "Count", cell: (r) => r[1] }]} />
        </Section>
      )}</Loading>
    </Modal>
  );
}
