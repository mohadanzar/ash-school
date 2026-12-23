import { useState } from "react";
import { Link } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { api, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { ErrorBox, Spinner, money } from "@/components/ui";
import { Badge, DataTable, Pager, fmtDate, useAction, usePaged } from "@/components/kit";
import { DownloadButton, Filters, Inline, ReasonModal, modeOpts } from "./common";

interface ReceiptRow { id: string; receipt_number: string; issued_on: string; is_void: boolean; void_reason: string | null; amount: number; payment_date: string; payment_mode: string; invoice_number: string; student: string; admission_number: string }

export function ReceiptsTab() {
  const { can } = useAuth();
  const run = useAction();
  const qc = useQueryClient();
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [voiding, setVoiding] = useState<ReceiptRow | null>(null);
  const q = usePaged<ReceiptRow>("receipts", "/receipts", { from, to });
  return (
    <>
      <Filters>
        <Inline label="From"><input className="input" type="date" value={from} onChange={(e) => { setFrom(e.target.value); q.setPage(1); }} /></Inline>
        <Inline label="To"><input className="input" type="date" value={to} onChange={(e) => { setTo(e.target.value); q.setPage(1); }} /></Inline>
      </Filters>
      <div className="card">
        {q.isLoading ? <Spinner /> : q.error ? <ErrorBox message={errorMessage(q.error)} /> : (
          <>
            <DataTable rows={q.data?.items ?? []} rowKey={(r) => r.id} empty="No receipts in this period." columns={[
              { header: "Receipt", cell: (r) => <>{r.receipt_number} {r.is_void && <Badge tone="bad">void</Badge>}</> },
              { header: "Student", cell: (r) => `${r.student} (${r.admission_number})` },
              { header: "Invoice", cell: (r) => r.invoice_number },
              { header: "Date", cell: (r) => fmtDate(r.payment_date) },
              { header: "Mode", cell: (r) => r.payment_mode.replace(/_/g, " ") },
              { header: "Amount", cell: (r) => money(r.amount), className: "text-right" },
              { header: "", cell: (r) => (
                <div className="flex gap-1">
                  <DownloadButton small url={`/receipts/${r.id}/pdf`} label="PDF" fallback={`${r.receipt_number}.pdf`} />
                  {!r.is_void && can("fees:read") && <button className="btn-ghost !px-2 !py-1 text-xs" onClick={() => run(async () => { await api.post(`/receipts/${r.id}/resend`); }, "Receipt sent to guardians")}>Resend</button>}
                  {!r.is_void && can("receipts:void") && <button className="btn-ghost !px-2 !py-1 text-xs text-red-700" onClick={() => setVoiding(r)}>Void</button>}
                </div>) },
            ]} />
            <Pager page={q.page} pageSize={20} total={q.data?.total ?? 0} onPage={q.setPage} />
          </>
        )}
      </div>
      <ReasonModal title={`Void receipt ${voiding?.receipt_number ?? ""}`} open={!!voiding} onClose={() => setVoiding(null)} submitLabel="Void receipt"
        onSubmit={(reason) => run(async () => { await api.post(`/receipts/${voiding!.id}/void`, { reason }); qc.invalidateQueries({ queryKey: ["receipts"] }); }, "Receipt voided and payment reversed")}>
        <p className="text-sm text-ink-soft">Voiding reverses the payment and restores the invoice balance.</p>
      </ReasonModal>
    </>
  );
}

interface PayRow { id: string; invoice_id: string; invoice_number: string; receipt_number: string | null; amount: number; payment_date: string; payment_mode: string; reference_number: string | null; status: string }

export function PaymentsTab() {
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [mode, setMode] = useState("");
  const [status, setStatus] = useState("");
  const q = usePaged<PayRow>("fee-payments", "/fees/payments", { from, to, mode, status });
  return (
    <>
      <Filters>
        <Inline label="From"><input className="input" type="date" value={from} onChange={(e) => { setFrom(e.target.value); q.setPage(1); }} /></Inline>
        <Inline label="To"><input className="input" type="date" value={to} onChange={(e) => { setTo(e.target.value); q.setPage(1); }} /></Inline>
        <Inline label="Mode"><select className="input" value={mode} onChange={(e) => { setMode(e.target.value); q.setPage(1); }}><option value="">All</option>{modeOpts.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</select></Inline>
        <Inline label="Status"><select className="input" value={status} onChange={(e) => { setStatus(e.target.value); q.setPage(1); }}><option value="">All</option>{["received", "cleared", "reversed"].map((s) => <option key={s} value={s}>{s}</option>)}</select></Inline>
      </Filters>
      <div className="card">
        {q.isLoading ? <Spinner /> : q.error ? <ErrorBox message={errorMessage(q.error)} /> : (
          <>
            <DataTable rows={q.data?.items ?? []} rowKey={(r) => r.id} empty="No payments found." columns={[
              { header: "Date", cell: (r) => fmtDate(r.payment_date) },
              { header: "Invoice", cell: (r) => <Link className="text-brand-700 underline" to={`/fees/invoices/${r.invoice_id}`}>{r.invoice_number}</Link> },
              { header: "Receipt", cell: (r) => r.receipt_number ?? "–" },
              { header: "Mode", cell: (r) => r.payment_mode.replace(/_/g, " ") },
              { header: "Reference", cell: (r) => r.reference_number ?? "–" },
              { header: "Amount", cell: (r) => money(r.amount), className: "text-right" },
              { header: "Status", cell: (r) => <Badge>{r.status}</Badge> },
            ]} />
            <Pager page={q.page} pageSize={20} total={q.data?.total ?? 0} onPage={q.setPage} />
          </>
        )}
      </div>
    </>
  );
}
