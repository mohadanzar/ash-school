import { useState } from "react";
import { Link } from "react-router-dom";
import { PageHeader, Section, Stat, Empty, money } from "@/components/ui";
import { Badge, DataTable, Loading, fmtDate, useGet } from "@/components/kit";
import { DownloadButton } from "./common";

interface Child { student_id: string; name: string; class: string; fees_outstanding: number; fees_overdue: number }
interface Ledger {
  total_billed: number; total_paid: number; balance: number;
  invoices: { id: string; invoice_number: string; billing_period: string; due_date: string; total_amount: number; paid_amount: number; balance: number; status: string }[];
  payments: { id: string; invoice_number: string; receipt_number: string | null; amount: number; payment_date: string; payment_mode: string; status: string }[];
}
interface Receipt { id: string; receipt_number: string; is_void: boolean }

export default function MyFees() {
  const dash = useGet<{ children: Child[] }>(["dashboard", "parent"], "/dashboard/parent");
  return (
    <>
      <PageHeader title="My fees" subtitle="Invoices, balance and payment history for your children. Fees are paid at the school office." />
      <Loading q={dash}>{(d) => d.children.length === 0 ? <Empty>No children are linked to your account yet.</Empty> : (
        <div className="space-y-6">{d.children.map((c) => <ChildFees key={c.student_id} child={c} />)}</div>
      )}</Loading>
    </>
  );
}

function ChildFees({ child }: { child: Child }) {
  const [show, setShow] = useState(true);
  const ledger = useGet<Ledger>(["my-ledger", child.student_id], `/students/${child.student_id}/fees`);
  const receipts = useGet<{ items: Receipt[] }>(["my-receipts", child.student_id], "/receipts", { student_id: child.student_id, page_size: 100 });
  const rid = (n: string | null) => receipts.data?.items.find((r) => r.receipt_number === n);
  return (
    <section>
      <button className="mb-2 flex w-full items-baseline justify-between text-left" onClick={() => setShow(!show)}>
        <h2 className="font-display text-lg text-brand-900">{child.name} <span className="text-sm text-ink-soft">· {child.class}</span></h2>
        <span className="text-xs text-ink-faint">{show ? "Hide" : "Show"}</span>
      </button>
      {show && (
        <Loading q={ledger}>{(l) => (
          <>
            <div className="mb-4 grid gap-4 sm:grid-cols-3">
              <Stat label="Billed" value={money(l.total_billed)} /><Stat label="Paid" value={money(l.total_paid)} tone="good" />
              <Stat label="Balance due" value={money(l.balance)} tone={l.balance > 0 ? "warn" : "default"} hint={child.fees_overdue > 0 ? `${money(child.fees_overdue)} overdue` : undefined} />
            </div>
            <div className="grid gap-4 lg:grid-cols-2">
              <Section title="Invoices">
                <DataTable rows={l.invoices} rowKey={(r) => r.id} empty="No invoices yet." columns={[
                  { header: "Invoice", cell: (r) => <Link className="text-brand-700 underline" to={`/fees/invoices/${r.id}`}>{r.invoice_number}</Link> },
                  { header: "Period", cell: (r) => r.billing_period }, { header: "Due", cell: (r) => fmtDate(r.due_date) },
                  { header: "Balance", cell: (r) => money(r.balance), className: "text-right" }, { header: "Status", cell: (r) => <Badge>{r.status}</Badge> },
                ]} />
              </Section>
              <Section title="Payment history">
                <DataTable rows={l.payments} rowKey={(r) => r.id} empty="No payments recorded yet." columns={[
                  { header: "Date", cell: (r) => fmtDate(r.payment_date) }, { header: "Invoice", cell: (r) => r.invoice_number },
                  { header: "Mode", cell: (r) => r.payment_mode.replace(/_/g, " ") }, { header: "Amount", cell: (r) => money(r.amount), className: "text-right" },
                  { header: "Status", cell: (r) => <Badge>{r.status}</Badge> },
                  { header: "Receipt", cell: (r) => { const x = rid(r.receipt_number); return x ? <DownloadButton small url={`/receipts/${x.id}/pdf`} label={x.receipt_number} fallback={`${x.receipt_number}.pdf`} /> : (r.receipt_number ?? "–"); } },
                ]} />
              </Section>
            </div>
          </>
        )}</Loading>
      )}
    </section>
  );
}
