import { useState } from "react";
import { Link } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { PageHeader, Section } from "@/components/ui";
import { Badge, Loading, SelectInput, useAction, useToast, opts } from "@/components/kit";
import { useYears } from "../administration/lookups";

interface Item { enrollment_id: string; student_name: string; admission_number: string; from_grade: string; from_section: string; suggested_action: string; target_grade: string | null; already_enrolled_in_target_year: boolean }
interface Preview { summary: Record<string, number>; items: Item[] }

export default function Promotions() {
  const years = useYears();
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [prev, setPrev] = useState<Preview | null>(null);
  const [actions, setActions] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const run = useAction();
  const toast = useToast();
  const qc = useQueryClient();

  const preview = async () => {
    if (!from || !to) { toast("Choose both academic years", "err"); return; }
    setBusy(true);
    let data: Preview | null = null;
    await run(async () => { data = (await api.post<Preview>("/promotions/preview", { from_year_id: from, to_year_id: to })).data; }, "Preview ready");
    setBusy(false);
    if (data) { const d = data as Preview; setPrev(d); setActions(Object.fromEntries(d.items.map((i) => [i.enrollment_id, i.suggested_action]))); }
  };
  const execute = async () => {
    if (!prev) return;
    const items = prev.items.filter((i) => !i.already_enrolled_in_target_year).map((i) => ({ enrollment_id: i.enrollment_id, action: actions[i.enrollment_id] }));
    if (items.length === 0) { toast("Nothing to promote", "err"); return; }
    if (!window.confirm(`Apply ${items.length} promotion decisions? This cannot be undone.`)) return;
    setBusy(true);
    const ok = await run(() => api.post("/promotions/execute", { from_year_id: from, to_year_id: to, items }), "Promotions applied");
    setBusy(false);
    if (ok) { setPrev(null); qc.invalidateQueries({ queryKey: ["students"] }); qc.invalidateQueries({ queryKey: ["sections"] }); }
  };

  return (
    <>
      <PageHeader title="Year-end promotions" subtitle="Review the suggested outcome for each student, adjust, then apply in one batch." actions={<Link to="/students" className="btn-ghost">Back to students</Link>} />
      <Section title="Select years">
        <Loading q={years}>{(d) => (
          <div className="flex flex-wrap items-end gap-3">
            <div className="w-56"><SelectInput label="From year" value={from} onChange={setFrom} options={opts(d.items, (y) => y.id, (y) => y.name)} /></div>
            <div className="w-56"><SelectInput label="To year" value={to} onChange={setTo} options={opts(d.items, (y) => y.id, (y) => y.name)} /></div>
            <button className="btn-primary" disabled={busy} onClick={preview}>Preview</button>
          </div>
        )}</Loading>
        <p className="mt-2 text-xs text-ink-faint">The target year needs sections for the next grades; create them under Classes & sections first.</p>
      </Section>
      {prev && (
        <div className="mt-4"><Section title={`Preview – promote ${prev.summary.promote}, repeat ${prev.summary.repeat}, graduate ${prev.summary.graduate}`}
          action={<button className="btn-primary" disabled={busy} onClick={execute}>Apply</button>}>
          {prev.items.length === 0 ? <p className="py-4 text-center text-sm text-ink-faint">No active enrollments in the source year.</p> : (
            <div className="overflow-x-auto"><table className="w-full">
              <thead><tr><th className="th">Student</th><th className="th">From</th><th className="th">To</th><th className="th">Action</th></tr></thead>
              <tbody>{prev.items.map((i) => (
                <tr key={i.enrollment_id} className="border-t border-black/5">
                  <td className="td">{i.student_name} <span className="text-xs text-ink-faint">{i.admission_number}</span></td>
                  <td className="td">{i.from_grade} – {i.from_section}</td>
                  <td className="td">{actions[i.enrollment_id] === "graduate" ? "Graduated" : actions[i.enrollment_id] === "repeat" ? i.from_grade : i.target_grade ?? "–"}</td>
                  <td className="td">{i.already_enrolled_in_target_year ? <Badge tone="neutral">already enrolled</Badge> : (
                    <select className="input !w-32 !py-1" value={actions[i.enrollment_id]} onChange={(e) => setActions({ ...actions, [i.enrollment_id]: e.target.value })}>
                      <option value="promote">Promote</option><option value="repeat">Repeat</option><option value="graduate">Graduate</option>
                    </select>)}</td>
                </tr>))}</tbody>
            </table></div>
          )}
        </Section></div>
      )}
    </>
  );
}
