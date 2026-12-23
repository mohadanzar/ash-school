import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { PageHeader, Section, Stat, money } from "@/components/ui";
import { Badge, DataTable, Loading, Modal, SelectInput, TextArea, TextInput, fmtDate, today, useAction, useGet } from "@/components/kit";
import { DownloadButton, ReasonModal, modeOpts, num } from "./common";

interface Payment { id: string; amount: number; payment_date: string; payment_mode: string; status: string; receipt_number: string | null; receipt_id: string | null }
interface Invoice {
  id: string; invoice_number: string; billing_period: string; issue_date: string; due_date: string;
  subtotal: number; concession_total: number; fine_amount: number; total_amount: number; paid_amount: number; balance: number; status: string;
  student: { name: string; admission_number: string; grade: string; section: string } | null;
  items: { fee_category_id: number; description: string | null; amount: number }[];
  payments: Payment[];
}

export default function InvoiceDetail() {
  const { id } = useParams();
  const { can } = useAuth();
  const qc = useQueryClient();
  const run = useAction();
  const q = useGet<Invoice>(["fee-invoice", id], `/fees/invoices/${id}`);
  const [pay, setPay] = useState(false);
  const [fine, setFine] = useState(false);
  const [cancel, setCancel] = useState(false);
  const [reverse, setReverse] = useState<Payment | null>(null);
  const [refund, setRefund] = useState<Payment | null>(null);
  const refresh = () => { qc.invalidateQueries({ queryKey: ["fee-invoice"] }); qc.invalidateQueries({ queryKey: ["fee-invoices"] }); };
  return (
    <Loading q={q}>{(inv) => {
      const open = inv.status !== "cancelled" && inv.status !== "paid";
      return (
        <>
          <Link to="/fees" className="mb-2 inline-flex items-center gap-1 text-sm text-ink-soft hover:text-ink"><ArrowLeft className="h-4 w-4" />Back to fees</Link>
          <PageHeader title={`Invoice ${inv.invoice_number}`}
            subtitle={inv.student ? `${inv.student.name} · ${inv.student.admission_number} · ${inv.student.grade} ${inv.student.section} · ${inv.billing_period}` : inv.billing_period}
            actions={<div className="flex flex-wrap gap-2">
              {can("fees:collect") && inv.balance > 0 && inv.status !== "cancelled" && <button className="btn-primary" onClick={() => setPay(true)}>Record payment</button>}
              {can("fees:invoice") && open && <button className="btn-ghost" onClick={() => setFine(true)}>Add fine</button>}
              {can("fees:invoice") && inv.status !== "cancelled" && <button className="btn-ghost text-red-700" onClick={() => setCancel(true)}>Cancel invoice</button>}
            </div>} />
          <div className="mb-4 grid gap-4 sm:grid-cols-4">
            <Stat label="Total" value={money(inv.total_amount)} hint={`Due ${fmtDate(inv.due_date)}`} />
            <Stat label="Paid" value={money(inv.paid_amount)} tone="good" />
            <Stat label="Balance" value={money(inv.balance)} tone={inv.balance > 0 ? "warn" : "default"} />
            <div className="card"><div className="label">Status</div><Badge>{inv.status}</Badge><div className="mt-2 text-xs text-ink-faint">Issued {fmtDate(inv.issue_date)}</div></div>
          </div>
          <div className="grid gap-4 lg:grid-cols-2">
            <Section title="Line items">
              <DataTable rows={inv.items} rowKey={(r) => String(r.fee_category_id)} columns={[
                { header: "Fee", cell: (r) => r.description ?? `Category ${r.fee_category_id}` },
                { header: "Amount", cell: (r) => money(r.amount), className: "text-right" },
              ]} />
              <dl className="mt-3 space-y-1 border-t border-black/5 pt-3 text-sm">
                <div className="flex justify-between"><dt>Subtotal</dt><dd>{money(inv.subtotal)}</dd></div>
                <div className="flex justify-between"><dt>Concession</dt><dd>- {money(inv.concession_total)}</dd></div>
                <div className="flex justify-between"><dt>Fine</dt><dd>{money(inv.fine_amount)}</dd></div>
                <div className="flex justify-between font-semibold"><dt>Total</dt><dd>{money(inv.total_amount)}</dd></div>
              </dl>
            </Section>
            <Section title="Payments">
              <DataTable rows={inv.payments} rowKey={(r) => r.id} empty="No payments yet." columns={[
                { header: "Date", cell: (r) => fmtDate(r.payment_date) },
                { header: "Mode", cell: (r) => r.payment_mode.replace(/_/g, " ") },
                { header: "Amount", cell: (r) => money(r.amount), className: "text-right" },
                { header: "Status", cell: (r) => <Badge>{r.status}</Badge> },
                { header: "Receipt", cell: (r) => r.receipt_id && can("receipts:read") ? <DownloadButton small url={`/receipts/${r.receipt_id}/pdf`} label={r.receipt_number ?? "PDF"} fallback={`${r.receipt_number}.pdf`} /> : (r.receipt_number ?? "–") },
                { header: "", cell: (r) => (r.status === "received" || r.status === "cleared") && (
                  <div className="flex gap-1">
                    {can("fees:reverse") && <button className="btn-ghost !px-2 !py-1 text-xs" onClick={() => setReverse(r)}>Reverse</button>}
                    {can("fees:refund") && <button className="btn-ghost !px-2 !py-1 text-xs" onClick={() => setRefund(r)}>Refund</button>}
                  </div>) },
              ]} />
            </Section>
          </div>
          {pay && <PaymentModal inv={inv} onClose={() => setPay(false)} onDone={refresh} />}
          {fine && <FineModal id={inv.id} onClose={() => setFine(false)} onDone={refresh} />}
          <ReasonModal title="Cancel invoice" open={cancel} onClose={() => setCancel(false)} submitLabel="Cancel invoice"
            onSubmit={(reason) => run(async () => { await api.post(`/fees/invoices/${inv.id}/cancel`, null, { params: { reason } }); refresh(); }, "Invoice cancelled")} />
          <ReasonModal title="Reverse payment" open={!!reverse} onClose={() => setReverse(null)} submitLabel="Reverse payment"
            onSubmit={(reason) => run(async () => { await api.post(`/fees/payments/${reverse!.id}/reverse`, { reason }); refresh(); }, "Payment reversed; receipt voided")}>
            <p className="text-sm text-ink-soft">This voids the receipt and restores the invoice balance.</p>
          </ReasonModal>
          {refund && <RefundModal p={refund} onClose={() => setRefund(null)} onDone={refresh} />}
        </>
      );
    }}</Loading>
  );
}

function PaymentModal({ inv, onClose, onDone }: { inv: Invoice; onClose: () => void; onDone: () => void }) {
  const run = useAction();
  const [amount, setAmount] = useState(String(inv.balance));
  const [date, setDate] = useState(today());
  const [mode, setMode] = useState("cash");
  const [ref, setRef] = useState("");
  const [bank, setBank] = useState("");
  const [remarks, setRemarks] = useState("");
  const [key] = useState(() => (crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random().toString(16).slice(2)));
  const [busy, setBusy] = useState(false);
  return (
    <Modal title="Record payment" open onClose={onClose}>
      <form className="space-y-3" onSubmit={async (e) => {
        e.preventDefault(); setBusy(true);
        const ok = await run(async () => {
          await api.post("/fees/payments", {
            invoice_id: inv.id, amount: num(amount), payment_date: date, payment_mode: mode,
            reference_number: ref || null, bank_name: bank || null, remarks: remarks || null, idempotency_key: key,
          });
          onDone();
        }, "Payment recorded");
        setBusy(false);
        if (ok) onClose();
      }}>
        <p className="text-sm text-ink-soft">Balance: <b>{money(inv.balance)}</b></p>
        <TextInput label="Amount" type="number" value={amount} onChange={setAmount} required />
        <TextInput label="Payment date" type="date" value={date} onChange={setDate} required />
        <SelectInput label="Mode" value={mode} onChange={setMode} options={modeOpts} required />
        {mode !== "cash" && <TextInput label="Reference (cheque no. / UTR / transaction id)" value={ref} onChange={setRef} required />}
        {mode === "cheque" || mode === "dd" || mode === "bank_transfer" ? <TextInput label="Bank name" value={bank} onChange={setBank} /> : null}
        <TextArea label="Remarks" value={remarks} onChange={setRemarks} rows={2} />
        <div className="flex justify-end gap-2">
          <button type="button" className="btn-ghost" onClick={onClose}>Cancel</button>
          <button className="btn-primary" disabled={busy || num(amount) <= 0}>Record payment</button>
        </div>
      </form>
    </Modal>
  );
}

function FineModal({ id, onClose, onDone }: { id: string; onClose: () => void; onDone: () => void }) {
  const run = useAction();
  const [amount, setAmount] = useState("");
  const [reason, setReason] = useState("");
  return (
    <Modal title="Add fine" open onClose={onClose}>
      <form className="space-y-3" onSubmit={async (e) => {
        e.preventDefault();
        if (await run(async () => { await api.post(`/fees/invoices/${id}/fine`, { amount: num(amount), reason }); onDone(); }, "Fine added")) onClose();
      }}>
        <TextInput label="Fine amount" type="number" value={amount} onChange={setAmount} required />
        <TextInput label="Reason" value={reason} onChange={setReason} required />
        <div className="flex justify-end gap-2"><button type="button" className="btn-ghost" onClick={onClose}>Cancel</button><button className="btn-primary" disabled={num(amount) <= 0 || reason.trim().length < 3}>Add fine</button></div>
      </form>
    </Modal>
  );
}

function RefundModal({ p, onClose, onDone }: { p: Payment; onClose: () => void; onDone: () => void }) {
  const run = useAction();
  const [amount, setAmount] = useState(String(p.amount));
  const [mode, setMode] = useState("");
  const [reason, setReason] = useState("");
  return (
    <Modal title="Refund payment" open onClose={onClose}>
      <form className="space-y-3" onSubmit={async (e) => {
        e.preventDefault();
        if (await run(async () => { await api.post(`/fees/payments/${p.id}/refund`, { amount: num(amount), reason, mode: mode || null }); onDone(); }, "Refund recorded")) onClose();
      }}>
        <p className="text-sm text-ink-soft">Only payments on cancelled invoices or refundable fees (e.g. deposits) can be refunded.</p>
        <TextInput label="Refund amount" type="number" value={amount} onChange={setAmount} required />
        <SelectInput label="Refund mode" value={mode} onChange={setMode} options={modeOpts} placeholder="Not specified" />
        <TextInput label="Reason" value={reason} onChange={setReason} required />
        <div className="flex justify-end gap-2"><button type="button" className="btn-ghost" onClick={onClose}>Cancel</button><button className="btn-primary" disabled={num(amount) <= 0 || reason.trim().length < 3}>Refund</button></div>
      </form>
    </Modal>
  );
}
