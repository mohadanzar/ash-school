import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Sparkles } from "lucide-react";
import { api, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { PageHeader } from "@/components/ui";
import { Badge, Loading, fmtDate, useAction, useGet, useToast } from "@/components/kit";
import { Severity } from "./shared";

interface Insight { id: string; type: string; subject_type: string; severity: string; summary: string; status: string; generated_at: string; model_version: string }
const TYPES = ["attendance_risk", "student_performance", "class_analysis", "financial"];

export default function InsightsPage() {
  const { can } = useAuth();
  const run = useAction();
  const toast = useToast();
  const qc = useQueryClient();
  const [status, setStatus] = useState("new");
  const [severity, setSeverity] = useState("");
  const [type, setType] = useState("");
  const [busy, setBusy] = useState(false);
  const q = useGet<{ items: Insight[] }>(["ai-insights"], "/ai/insights", { status, severity, type });
  const refresh = () => qc.invalidateQueries({ queryKey: ["ai-insights"] });
  const review = (id: string, s: "reviewed" | "dismissed") => run(async () => { await api.patch(`/ai/insights/${id}`, { status: s }); refresh(); }, s === "reviewed" ? "Insight acknowledged" : "Insight dismissed");
  const sel = (v: string, set: (x: string) => void, label: string, options: string[]) => (
    <div className="min-w-[10rem]"><label className="label">{label}</label>
      <select className="input" value={v} onChange={(e) => set(e.target.value)}><option value="">All</option>{options.map((o) => <option key={o} value={o}>{o.replace(/_/g, " ")}</option>)}</select></div>
  );
  return (
    <>
      <PageHeader title="AI insights" subtitle="Automatic observations from attendance, results and finance data"
        actions={can("ai:manage") && (
          <button className="btn-primary" disabled={busy} onClick={async () => {
            setBusy(true);
            try {
              const r = (await api.post<{ created: number }>("/ai/insights/generate")).data;
              refresh();
              toast(r.created ? `${r.created} new insight(s) generated` : "No new insights found");
            } catch (e) { toast(errorMessage(e), "err"); }
            setBusy(false);
          }}><Sparkles className="mr-1 h-4 w-4" />Generate now</button>)} />
      <div className="mb-4 flex flex-wrap gap-3">
        {sel(status, setStatus, "Status", ["new", "reviewed", "dismissed"])}
        {sel(severity, setSeverity, "Severity", ["alert", "watch", "info"])}
        {sel(type, setType, "Type", TYPES)}
      </div>
      <Loading q={q}>{(d) => d.items.length === 0 ? <div className="card text-center text-sm text-ink-faint">No insights match. {can("ai:manage") ? "Use Generate now to analyse the latest data." : ""}</div> : (
        <div className="space-y-3">
          {d.items.map((i) => (
            <div key={i.id} className="card flex flex-wrap items-start justify-between gap-3">
              <div className="min-w-0 flex-1">
                <div className="mb-1 flex flex-wrap items-center gap-2"><Severity value={i.severity} /><Badge tone="neutral">{i.type}</Badge><Badge>{i.status}</Badge><span className="text-xs text-ink-faint">{fmtDate(i.generated_at)}</span></div>
                <p className="text-sm">{i.summary}</p>
              </div>
              {can("ai:review") && i.status === "new" && (
                <div className="flex gap-2"><button className="btn-ghost" onClick={() => review(i.id, "reviewed")}>Acknowledge</button><button className="btn-ghost" onClick={() => review(i.id, "dismissed")}>Dismiss</button></div>)}
            </div>
          ))}
        </div>
      )}</Loading>
    </>
  );
}
