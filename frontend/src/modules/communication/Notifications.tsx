import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Lock } from "lucide-react";
import { api } from "@/lib/api";
import { PageHeader } from "@/components/ui";
import { Loading, Pager, Tabs, useAction, useGet, usePaged } from "@/components/kit";
import { fmtDateTime } from "./lib";

interface Notif { id: string; type: string; title: string | null; body: string | null; created_at: string; is_read: boolean }
type NotifPage = { items: Notif[]; total: number; page: number; page_size: number; unread_count: number };
interface Prefs { mandatory_email_types: string[]; items: { notification_type: string; channel: string; enabled: boolean }[] }
const TYPES: [string, string][] = [
  ["announcement", "Announcements"], ["holiday", "Holidays"], ["fee_due", "Fee reminders"], ["payment_received", "Payment receipts"],
  ["absence", "Absence alerts"], ["assignment", "Assignments"], ["result", "Results"], ["report_card", "Report cards"],
  ["message", "Messages"], ["meeting", "Meeting updates"],
];

export default function Notifications() {
  const [tab, setTab] = useState("inbox");
  return (
    <>
      <PageHeader title="Notifications" subtitle="Your in-app notifications and email preferences" />
      <Tabs tabs={[{ id: "inbox", label: "Inbox" }, { id: "prefs", label: "Email preferences" }]} value={tab} onChange={setTab} />
      {tab === "inbox" ? <Inbox /> : <Preferences />}
    </>
  );
}

function Inbox() {
  const qc = useQueryClient();
  const run = useAction();
  const [status, setStatus] = useState("");
  const list = usePaged<Notif>("notifications", "/notifications", { status });
  const refresh = () => qc.invalidateQueries({ queryKey: ["notifications"] });
  const unread = (list.data as NotifPage | undefined)?.unread_count ?? 0;
  return (
    <>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div className="flex gap-2">
          {[["", "All"], ["unread", "Unread"], ["read", "Read"]].map(([v, l]) => (
            <button key={v} className={status === v ? "btn-primary" : "btn-ghost"} onClick={() => { setStatus(v); list.setPage(1); }}>{l}</button>
          ))}
        </div>
        <button className="btn-ghost" disabled={unread === 0} onClick={async () => { if (await run(() => api.post("/notifications/read-all"), "All marked as read")) refresh(); }}>Mark all read ({unread})</button>
      </div>
      <Loading q={list}>{(d) => d.items.length === 0 ? <div className="card text-center text-sm text-ink-faint">No notifications.</div> : (
        <div className="card divide-y divide-black/5 !p-0">
          {d.items.map((n) => (
            <div key={n.id} className={`flex items-start gap-3 px-4 py-3 ${n.is_read ? "" : "bg-brand-50"}`}>
              <span className={`mt-2 h-2 w-2 shrink-0 rounded-full ${n.is_read ? "bg-transparent" : "bg-brand-600"}`} />
              <div className="min-w-0 flex-1">
                <div className="text-sm font-medium">{n.title ?? n.type}</div>
                {n.body && <p className="text-sm text-ink-soft">{n.body}</p>}
                <p className="mt-1 text-xs text-ink-faint">{fmtDateTime(n.created_at)} · {n.type.replace(/_/g, " ")}</p>
              </div>
              {!n.is_read && <button className="btn-ghost !py-1 text-xs" onClick={async () => { if (await run(() => api.post(`/notifications/${n.id}/read`), "Marked as read")) refresh(); }}>Mark read</button>}
            </div>
          ))}
        </div>
      )}</Loading>
      {list.data && <Pager page={list.page} pageSize={list.data.page_size} total={list.data.total} onPage={list.setPage} />}
    </>
  );
}

function Preferences() {
  const run = useAction();
  const q = useGet<Prefs>(["notif-prefs"], "/notifications/preferences");
  const [local, setLocal] = useState<Record<string, boolean>>({});
  useEffect(() => {
    if (q.data) setLocal(Object.fromEntries(q.data.items.filter((i) => i.channel === "email").map((i) => [i.notification_type, i.enabled])));
  }, [q.data]);
  return (
    <Loading q={q}>{(p) => (
      <div className="card max-w-xl">
        <p className="mb-3 text-sm text-ink-soft">In-app notifications are always on. Choose which emails you receive.</p>
        <ul className="divide-y divide-black/5">
          {TYPES.map(([type, label]) => {
            const locked = p.mandatory_email_types.includes(type);
            const on = locked || (local[type] ?? true);
            return (
              <li key={type} className="flex items-center justify-between py-2 text-sm">
                <span className="flex items-center gap-2">{label}{locked && <span className="inline-flex items-center gap-1 text-xs text-ink-faint"><Lock className="h-3 w-3" />Required</span>}</span>
                <input type="checkbox" checked={on} disabled={locked} aria-label={`${label} email`}
                  onChange={async (e) => {
                    const enabled = e.target.checked;
                    setLocal({ ...local, [type]: enabled });
                    const ok = await run(() => api.put("/notifications/preferences", { items: [{ notification_type: type, channel: "email", enabled }] }), "Preference saved");
                    if (!ok) setLocal({ ...local, [type]: !enabled });
                  }} />
              </li>
            );
          })}
        </ul>
      </div>
    )}</Loading>
  );
}
