import { ReactNode, useState } from "react";
import { Download } from "lucide-react";
import { api } from "@/lib/api";
import { Modal, TextArea, useAction, useGet } from "@/components/kit";

export interface Grade { id: number; name: string }
export interface SectionRow { id: string; name: string; grade_id: number; grade: string }
export interface Year { id: string; name: string; status: string }

export const useGrades = () => useGet<{ items: Grade[] }>(["grades"], "/grades");
export const useSections = (gradeId?: string) => useGet<{ items: SectionRow[] }>(["sections"], "/sections", { grade_id: gradeId });
export const useYears = () => useGet<{ items: Year[] }>(["years"], "/academic-years");

export const MODES = ["cash", "upi", "cheque", "bank_transfer", "card_pos", "dd"];
export const modeOpts = MODES.map((m) => ({ value: m, label: m.replace(/_/g, " ").toUpperCase() }));
export const FREQS = ["one_time", "monthly", "quarterly", "half_yearly", "annual"];
export const freqOpts = FREQS.map((m) => ({ value: m, label: m.replace(/_/g, " ") }));

export const num = (v: unknown) => Number(v ?? 0);
export const thisMonth = () => new Date().toISOString().slice(0, 7);

/** Download an authenticated file (PDF/CSV) via axios blob. Backend errors arrive as a Blob; decode them so toasts show the message. */
export async function downloadFile(url: string, params: Record<string, unknown> = {}, fallback = "download") {
  try {
    const res = await api.get<Blob>(url, { params, responseType: "blob" });
    const cd = String(res.headers["content-disposition"] ?? "");
    const name = /filename="?([^";]+)"?/.exec(cd)?.[1] ?? fallback;
    const href = URL.createObjectURL(res.data);
    const a = document.createElement("a");
    a.href = href; a.download = name; document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(href), 1000);
  } catch (e) {
    const r = (e as { response?: { data?: unknown } }).response;
    if (r?.data instanceof Blob) {
      try { r.data = JSON.parse(await r.data.text()); } catch { /* not json */ }
    }
    throw e;
  }
}

export function DownloadButton({ url, params, label, fallback, small }: { url: string; params?: Record<string, unknown>; label: string; fallback?: string; small?: boolean }) {
  const run = useAction();
  const [busy, setBusy] = useState(false);
  return (
    <button className={small ? "btn-ghost !px-2 !py-1 text-xs" : "btn-ghost"} disabled={busy} onClick={async () => {
      setBusy(true);
      await run(() => downloadFile(url, params, fallback), "Download started");
      setBusy(false);
    }}><Download className="mr-1 h-4 w-4" />{label}</button>
  );
}

/** Modal that asks for a reason (min 3 chars) and calls onSubmit. */
export function ReasonModal({ title, open, onClose, onSubmit, submitLabel, children }: { title: string; open: boolean; onClose: () => void; onSubmit: (reason: string) => Promise<boolean>; submitLabel: string; children?: ReactNode }) {
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <Modal title={title} open={open} onClose={onClose}>
      <form className="space-y-3" onSubmit={async (e) => {
        e.preventDefault(); setBusy(true);
        const ok = await onSubmit(reason.trim());
        setBusy(false);
        if (ok) { setReason(""); onClose(); }
      }}>
        {children}
        <TextArea label="Reason" value={reason} onChange={setReason} />
        <div className="flex justify-end gap-2">
          <button type="button" className="btn-ghost" onClick={onClose}>Cancel</button>
          <button className="btn-primary" disabled={busy || reason.trim().length < 3}>{submitLabel}</button>
        </div>
      </form>
    </Modal>
  );
}

export function Filters({ children }: { children: ReactNode }) {
  return <div className="mb-4 flex flex-wrap items-end gap-3">{children}</div>;
}
export function Inline({ label, children }: { label: string; children: ReactNode }) {
  return <div className="min-w-[10rem]"><label className="label">{label}</label>{children}</div>;
}
