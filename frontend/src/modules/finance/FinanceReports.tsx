import { useState } from "react";
import { PageHeader, Stat, money } from "@/components/ui";
import { Loading, Tabs, opts, today, useGet } from "@/components/kit";
import { DownloadButton, Filters, Inline, useYears } from "./common";

interface Report { title: string; columns: string[]; rows: (string | number | null)[][]; total?: number; by_mode?: Record<string, number>; total_income?: number; total_expense?: number; total_in?: number; total_out?: number; cash_in_hand_movement?: number; date?: string }

const REPORTS = [
  { id: "collection-summary", label: "Collection summary" }, { id: "outstanding", label: "Outstanding ageing" }, { id: "income-expense", label: "Income vs expense" },
  { id: "grade-wise", label: "Grade-wise" }, { id: "budget-vs-actual", label: "Budget vs actual" }, { id: "day-book", label: "Day book" },
];
const MONEY_COLS = new Set(["amount", "billed", "collected", "outstanding", "income", "expense", "net", "planned", "actual", "remaining", "in", "out"]);

export default function FinanceReports() {
  const [tab, setTab] = useState("collection-summary");
  const [from, setFrom] = useState(() => today().slice(0, 8) + "01");
  const [to, setTo] = useState(today());
  const [day, setDay] = useState(today());
  const [year, setYear] = useState("");
  const years = useYears();
  const params: Record<string, unknown> = tab === "collection-summary" ? { from, to } : tab === "day-book" ? { date: day } : tab === "income-expense" || tab === "budget-vs-actual" ? { year } : {};
  const url = `/reports/finance/${tab}`;
  const q = useGet<Report>(["fin-report", tab], url, params, tab !== "collection-summary" || (!!from && !!to));
  return (
    <>
      <PageHeader title="Finance reports" subtitle="View on screen or download as CSV / PDF" />
      <Tabs tabs={REPORTS} value={tab} onChange={setTab} />
      <Filters>
        {tab === "collection-summary" && <><Inline label="From"><input className="input" type="date" value={from} onChange={(e) => setFrom(e.target.value)} /></Inline><Inline label="To"><input className="input" type="date" value={to} onChange={(e) => setTo(e.target.value)} /></Inline></>}
        {tab === "day-book" && <Inline label="Date"><input className="input" type="date" value={day} onChange={(e) => setDay(e.target.value)} /></Inline>}
        {(tab === "income-expense" || tab === "budget-vs-actual") && <Inline label="Academic year"><select className="input" value={year} onChange={(e) => setYear(e.target.value)}><option value="">Current</option>{opts(years.data?.items, (y) => y.id, (y) => y.name).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</select></Inline>}
        <div className="ml-auto flex gap-2">
          <DownloadButton url={url} params={{ ...params, format: "csv" }} label="CSV" fallback={`${tab}.csv`} />
          <DownloadButton url={url} params={{ ...params, format: "pdf" }} label="PDF" fallback={`${tab}.pdf`} />
        </div>
      </Filters>
      <Loading q={q}>{(r) => (
        <>
          <div className="mb-4 grid gap-4 sm:grid-cols-3">
            {r.total != null && <Stat label="Total" value={money(r.total)} />}
            {r.total_income != null && <Stat label="Income" value={money(r.total_income)} tone="good" />}
            {r.total_expense != null && <Stat label="Expense" value={money(r.total_expense)} tone="warn" />}
            {r.total_in != null && <Stat label="Total in" value={money(r.total_in)} tone="good" />}
            {r.total_out != null && <Stat label="Total out" value={money(r.total_out)} tone="warn" />}
            {r.cash_in_hand_movement != null && <Stat label="Cash movement" value={money(r.cash_in_hand_movement)} />}
            {r.by_mode && Object.entries(r.by_mode).map(([m, v]) => <Stat key={m} label={m.replace(/_/g, " ")} value={money(v)} />)}
          </div>
          <div className="card overflow-x-auto">
            <h2 className="mb-3 text-sm font-semibold">{r.title}</h2>
            {r.rows.length === 0 ? <p className="py-4 text-center text-sm text-ink-faint">No data for this selection.</p> : (
              <table className="w-full">
                <thead><tr>{r.columns.map((c) => <th key={c} className="th">{c}</th>)}</tr></thead>
                <tbody>{r.rows.map((row, i) => (
                  <tr key={i} className="border-t border-black/5">{row.map((cell, j) => {
                    const col = r.columns[j];
                    const isMoney = MONEY_COLS.has(col) && typeof cell === "number";
                    return <td key={j} className={isMoney ? "td text-right" : "td"}>{cell == null ? "–" : isMoney ? money(cell) : String(cell)}</td>;
                  })}</tr>))}
                </tbody>
              </table>
            )}
          </div>
        </>
      )}</Loading>
    </>
  );
}
