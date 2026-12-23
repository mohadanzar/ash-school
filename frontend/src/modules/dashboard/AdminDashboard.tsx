import { useQuery } from "@tanstack/react-query";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, errorMessage } from "@/lib/api";
import { ErrorBox, PageHeader, Section, Spinner, Stat, money } from "@/components/ui";
import ReportsPage from "@/modules/reports/ReportsPage";
import AiCard from "./AiCard";
import Upcoming, { UpcomingItem } from "./Upcoming";

interface Data {
  strength: { total: number; by_grade: { grade: string; students: number }[] };
  attendance_today: { sections_total: number; sections_submitted: number; present: number; absent: number; percentage: number | null };
  fees: { collected_today: number; collected_this_month: number; overdue_total: number; overdue_invoices: number };
  pending_actions: { expenses_to_approve: number; report_cards_awaiting_approval: number; ai_alerts: number };
  upcoming: UpcomingItem[];
}

export default function AdminDashboard() {
  const q = useQuery({ queryKey: ["dashboard", "admin"], queryFn: async () => (await api.get<Data>("/dashboard/admin")).data });
  if (q.isLoading) return <Spinner />;
  if (q.error || !q.data) return <ErrorBox message={errorMessage(q.error)} />;
  const d = q.data;
  const att = d.attendance_today;
  return (
    <>
      <PageHeader title="Today at school" subtitle={new Date().toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long" })} />
      <div className="mb-6"><AiCard /></div>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="Students" value={d.strength.total} />
        <Stat label="Attendance today" value={att.percentage == null ? "–" : `${att.percentage}%`} hint={`${att.sections_submitted} of ${att.sections_total} classes submitted`}
          tone={att.sections_submitted < att.sections_total ? "warn" : "good"} />
        <Stat label="Collected this month" value={money(d.fees.collected_this_month)} hint={`${money(d.fees.collected_today)} today`} />
        <Stat label="Overdue fees" value={money(d.fees.overdue_total)} hint={`${d.fees.overdue_invoices} invoices`} tone={d.fees.overdue_invoices ? "warn" : "good"} />
      </div>
      <div className="mt-6 grid gap-4 lg:grid-cols-3">
        <div className="lg:col-span-2">
          <Section title="Students by grade">
            <div className="h-64">
              <ResponsiveContainer>
                <BarChart data={d.strength.by_grade}>
                  <CartesianGrid vertical={false} stroke="#0000000d" />
                  <XAxis dataKey="grade" tick={{ fontSize: 12 }} />
                  <YAxis allowDecimals={false} tick={{ fontSize: 12 }} />
                  <Tooltip />
                  <Bar dataKey="students" fill="#2f8f78" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </Section>
        </div>
        <Section title="Needs your attention">
          <ul className="space-y-3 text-sm">
            <li className="flex justify-between"><span>Expenses to approve</span><b>{d.pending_actions.expenses_to_approve}</b></li>
            <li className="flex justify-between"><span>Report cards to approve</span><b>{d.pending_actions.report_cards_awaiting_approval}</b></li>
            <li className="flex justify-between"><span>New AI alerts</span><b>{d.pending_actions.ai_alerts}</b></li>
          </ul>
        </Section>
      </div>
      <div className="mt-4"><Upcoming items={d.upcoming} /></div>
      <div className="mt-8">
        <h2 className="mb-3 font-display text-xl text-brand-900">Reports</h2>
        <ReportsPage embedded />
      </div>
    </>
  );
}
