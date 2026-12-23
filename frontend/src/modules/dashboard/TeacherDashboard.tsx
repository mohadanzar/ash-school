import { useQuery } from "@tanstack/react-query";
import { api, errorMessage } from "@/lib/api";
import { Empty, ErrorBox, PageHeader, Section, Spinner, Stat } from "@/components/ui";
import AiCard from "./AiCard";
import Upcoming, { UpcomingItem } from "./Upcoming";

interface Data {
  todays_classes: { period: string; start_time: string; end_time: string; subject: string; class: string; is_substitution: boolean }[];
  unmarked_attendance: { section_id: string; section: string }[];
  pending_marks_entry: { exam: string; section: string; remaining: number }[];
  unread_messages: number;
  meeting_requests_waiting: number;
  unread_notifications: number;
  upcoming: UpcomingItem[];
}

export default function TeacherDashboard() {
  const q = useQuery({ queryKey: ["dashboard", "teacher"], queryFn: async () => (await api.get<Data>("/dashboard/teacher")).data });
  if (q.isLoading) return <Spinner />;
  if (q.error || !q.data) return <ErrorBox message={errorMessage(q.error)} />;
  const d = q.data;
  return (
    <>
      <PageHeader title="Your day" subtitle={new Date().toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long" })} />
      <div className="mb-6"><AiCard /></div>
      <div className="grid gap-4 sm:grid-cols-3">
        <Stat label="Attendance to mark" value={d.unmarked_attendance.length} tone={d.unmarked_attendance.length ? "warn" : "good"}
          hint={d.unmarked_attendance.map((u) => u.section).join(", ") || "All done"} />
        <Stat label="Messages" value={d.unread_messages} hint={`${d.meeting_requests_waiting} meeting requests`} />
        <Stat label="Notifications" value={d.unread_notifications} />
      </div>
      <div className="mt-6 grid gap-4 lg:grid-cols-2">
        <Section title="Today's classes">
          {d.todays_classes.length === 0 ? <Empty>No classes today.</Empty> : (
            <table className="w-full">
              <thead><tr><th className="th">Period</th><th className="th">Time</th><th className="th">Class</th><th className="th">Subject</th></tr></thead>
              <tbody>{d.todays_classes.map((c, i) => (
                <tr key={i} className="border-t border-black/5">
                  <td className="td">{c.period}</td>
                  <td className="td text-ink-soft">{c.start_time.slice(0, 5)}–{c.end_time.slice(0, 5)}</td>
                  <td className="td">{c.class}</td>
                  <td className="td">{c.subject}{c.is_substitution && <span className="ml-2 rounded bg-amber-500/20 px-1.5 text-xs">substitute</span>}</td>
                </tr>))}</tbody>
            </table>
          )}
        </Section>
        <Section title="Marks waiting for you">
          {d.pending_marks_entry.length === 0 ? <Empty>No marks pending.</Empty> : (
            <ul className="divide-y divide-black/5 text-sm">
              {d.pending_marks_entry.map((m, i) => (
                <li key={i} className="flex justify-between py-2"><span>{m.exam} · {m.section}</span><b>{m.remaining} left</b></li>
              ))}
            </ul>
          )}
        </Section>
      </div>
      <div className="mt-4"><Upcoming items={d.upcoming} /></div>
    </>
  );
}
