import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { PageHeader } from "@/components/ui";
import { Badge, DataTable, Loading, fmtDate, opts, useGet, useToast } from "@/components/kit";
import { useSectionList } from "./shared";

interface Pred { enrollment_id: string; student: string; section: string; risk_score: number; risk_level: string; horizon_days: number; factors: { label: string; value: string; weight: number }[] }

export default function RiskPage() {
  const { can } = useAuth();
  const toast = useToast();
  const qc = useQueryClient();
  const [section, setSection] = useState("");
  const [level, setLevel] = useState("");
  const [busy, setBusy] = useState(false);
  const sections = useSectionList();
  const q = useGet<{ prediction_date: string | null; items: Pred[] }>(["ai-pred"], "/ai/attendance/predictions", { section_id: section, risk_level: level });
  return (
    <>
      <PageHeader title="Attendance risk" subtitle="Students more likely to be absent in the coming days, with the main contributing factors"
        actions={can("ai:manage") && <button className="btn-primary" disabled={busy} onClick={async () => {
          setBusy(true);
          try { const r = (await api.post<{ predicted: number }>("/ai/attendance/predictions/run")).data; qc.invalidateQueries({ queryKey: ["ai-pred"] }); toast(`Predictions refreshed for ${r.predicted} student(s)`); } catch (e) { toast(errorMessage(e), "err"); }
          setBusy(false);
        }}>Run predictions now</button>} />
      <div className="mb-4 flex flex-wrap gap-3">
        <div className="min-w-[10rem]"><label className="label">Section</label><select className="input" value={section} onChange={(e) => setSection(e.target.value)}><option value="">All</option>{opts(sections.data?.items, (s) => s.id, (s) => `${s.grade} ${s.name}`).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</select></div>
        <div className="min-w-[10rem]"><label className="label">Risk level</label><select className="input" value={level} onChange={(e) => setLevel(e.target.value)}><option value="">All</option>{["high", "medium", "low"].map((l) => <option key={l} value={l}>{l}</option>)}</select></div>
      </div>
      <Loading q={q}>{(d) => (
        <div className="card">
          {d.prediction_date && <p className="mb-3 text-xs text-ink-faint">Predictions as of {fmtDate(d.prediction_date)}</p>}
          <DataTable rows={d.items} rowKey={(r) => r.enrollment_id} empty="No predictions yet. Students need a few weeks of attendance history." columns={[
            { header: "Student", cell: (r) => r.student }, { header: "Section", cell: (r) => r.section },
            { header: "Risk", cell: (r) => <div className="flex items-center gap-2"><Badge tone={r.risk_level === "high" ? "bad" : r.risk_level === "medium" ? "warn" : "good"}>{r.risk_level}</Badge><span className="text-xs text-ink-faint">{Math.round(Number(r.risk_score) * 100)}%</span></div> },
            { header: `Next ${d.items[0]?.horizon_days ?? ""} days`, cell: () => "Absence risk" },
            { header: "Top factors", cell: (r) => r.factors.length ? <ul className="space-y-0.5 text-xs">{r.factors.map((f) => <li key={f.label}>{f.label}: <b>{f.value}</b></li>)}</ul> : "–" },
          ]} />
        </div>
      )}</Loading>
    </>
  );
}
