import { useQuery } from "@tanstack/react-query";
import { api, errorMessage } from "@/lib/api";
import { Empty, ErrorBox, PageHeader, Section, Spinner, money } from "@/components/ui";
import AiCard from "./AiCard";
import Upcoming, { UpcomingItem } from "./Upcoming";

interface Child {
  student_id: string; name: string; class: string;
  attendance_percentage: number | null; attendance_today: string | null;
  latest_result: { exam: string; percentage: number } | null;
  performance_note: string | null; fees_outstanding: number; fees_overdue: number;
}
interface Data {
  children: Child[];
  recent_announcements: { title: string; body: string; created_at: string }[];
  upcoming: UpcomingItem[];
}

export default function ParentDashboard() {
  const q = useQuery({ queryKey: ["dashboard", "parent"], queryFn: async () => (await api.get<Data>("/dashboard/parent")).data });
  if (q.isLoading) return <Spinner />;
  if (q.error || !q.data) return <ErrorBox message={errorMessage(q.error)} />;
  const d = q.data;
  return (
    <>
      <PageHeader title="Welcome" subtitle="How your children are doing" />
      <div className="mb-6"><AiCard /></div>
      {d.children.length === 0 && <Empty>No children are linked to your account yet.</Empty>}
      <div className="grid gap-4 md:grid-cols-2">
        {d.children.map((c) => (
          <div key={c.student_id} className="card">
            <div className="flex items-baseline justify-between">
              <h2 className="font-display text-xl text-brand-900">{c.name}</h2>
              <span className="text-sm text-ink-soft">{c.class}</span>
            </div>
            <dl className="mt-4 grid grid-cols-3 gap-3 text-sm">
              <div><dt className="label">Attendance</dt><dd className="text-lg font-semibold">{c.attendance_percentage == null ? "–" : `${c.attendance_percentage}%`}</dd>
                <dd className="text-xs capitalize text-ink-faint">{c.attendance_today ? `today: ${c.attendance_today}` : ""}</dd></div>
              <div><dt className="label">Latest result</dt><dd className="text-lg font-semibold">{c.latest_result ? `${c.latest_result.percentage}%` : "–"}</dd>
                <dd className="text-xs text-ink-faint">{c.latest_result?.exam}</dd></div>
              <div><dt className="label">Fees due</dt><dd className={c.fees_overdue ? "text-lg font-semibold text-amber-500" : "text-lg font-semibold"}>{money(c.fees_outstanding)}</dd>
                {c.fees_overdue > 0 && <dd className="text-xs text-amber-500">{money(c.fees_overdue)} overdue</dd>}</div>
            </dl>
            {c.performance_note && <p className="mt-4 text-sm text-ink-soft">{c.performance_note}</p>}
          </div>
        ))}
      </div>
      <div className="mt-6 grid gap-4 lg:grid-cols-2">
        <Section title="Recent announcements">
          {d.recent_announcements.length === 0 ? <Empty>No announcements.</Empty> : (
            <ul className="space-y-3">{d.recent_announcements.map((a, i) => (
              <li key={i}><div className="text-sm font-medium">{a.title}</div><div className="line-clamp-2 text-sm text-ink-soft">{a.body}</div></li>))}</ul>
          )}
        </Section>
        <Upcoming items={d.upcoming} />
      </div>
    </>
  );
}
