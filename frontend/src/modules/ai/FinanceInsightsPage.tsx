import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { PageHeader, Section, Stat, money } from "@/components/ui";
import { DataTable, Loading, fmtDate, useGet } from "@/components/kit";
import { CHART, Narrative } from "./shared";

interface Fin {
  narrative: string; collection_rate: number; collection_trend: { month: string; collected: number }[]; ageing: Record<string, number>;
  students_at_overdue_risk: { student: string | null; overdue_amount: number }[];
  expense_anomalies: { type: string; category: string | null; this_month?: number; usual?: number; amount?: number; date?: string; description?: string | null; usual_median?: number }[];
  forecast: { based_on_last_months: number | null; expected_from_invoices_due_next_30_days: number; collection_rate_used: number };
}

export default function FinanceInsightsPage() {
  const q = useGet<Fin>(["ai-fin"], "/ai/finance/insights");
  return (
    <>
      <PageHeader title="Finance insights" subtitle="Collection trends, overdue risk, spending anomalies and a short-term forecast" />
      <Loading q={q}>{(d) => (
        <>
          {d.narrative && <Narrative>{d.narrative}</Narrative>}
          <div className="mb-4 grid gap-4 sm:grid-cols-3">
            <Stat label="Collection rate" value={`${Math.round(d.collection_rate * 100)}%`} tone="good" hint="Of fees due so far" />
            <Stat label="Avg monthly collection" value={d.forecast.based_on_last_months != null ? money(d.forecast.based_on_last_months) : "–"} hint="Last full months" />
            <Stat label="Expected next 30 days" value={money(d.forecast.expected_from_invoices_due_next_30_days)} hint={`At ${Math.round(d.forecast.collection_rate_used * 100)}% collection rate`} />
          </div>
          <div className="grid gap-4 lg:grid-cols-2">
            <Section title="Monthly collections">
              {d.collection_trend.length === 0 ? <p className="py-4 text-center text-sm text-ink-faint">No payments recorded recently.</p> : <div className="h-60"><ResponsiveContainer><LineChart data={d.collection_trend}><CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="month" fontSize={11} /><YAxis fontSize={11} /><Tooltip formatter={(v) => money(Number(v))} /><Line dataKey="collected" name="Collected" stroke={CHART.a} strokeWidth={2} /></LineChart></ResponsiveContainer></div>}
            </Section>
            <Section title="Overdue ageing (days)">
              <div className="h-60"><ResponsiveContainer><BarChart data={Object.entries(d.ageing).map(([k, v]) => ({ bucket: k, amount: v }))}><CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="bucket" fontSize={11} /><YAxis fontSize={11} /><Tooltip formatter={(v) => money(Number(v))} /><Bar dataKey="amount" name="Overdue" fill={CHART.b} /></BarChart></ResponsiveContainer></div>
            </Section>
            <Section title="Students at overdue risk (30+ days)">
              <DataTable rows={d.students_at_overdue_risk} rowKey={(r) => `${r.student}${r.overdue_amount}`} empty="No long-overdue balances." columns={[{ header: "Student", cell: (r) => r.student ?? "–" }, { header: "Overdue", cell: (r) => money(r.overdue_amount), className: "text-right" }]} />
            </Section>
            <Section title="Expense anomalies">
              <DataTable rows={d.expense_anomalies} rowKey={(r) => `${r.type}${r.category}${r.amount ?? r.this_month}`} empty="No unusual spending detected." columns={[
                { header: "Category", cell: (r) => r.category ?? "–" },
                { header: "Type", cell: (r) => r.type.replace(/_/g, " ") },
                { header: "Detail", cell: (r) => r.type === "monthly_spike" ? `${money(r.this_month ?? 0)} this month vs usual ${money(r.usual ?? 0)}` : `${money(r.amount ?? 0)} on ${fmtDate(r.date)} (median ${money(r.usual_median ?? 0)})${r.description ? ` – ${r.description}` : ""}` },
              ]} />
            </Section>
          </div>
        </>
      )}</Loading>
    </>
  );
}
