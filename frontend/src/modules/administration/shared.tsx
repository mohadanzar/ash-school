import { Copy } from "lucide-react";
import { Modal, useToast } from "@/components/kit";

/** Shows a one-time temporary password / login returned by the backend. */
export function CredentialsModal({ title = "Temporary password", identifier, password, onClose }: { title?: string; identifier?: string | null; password: string | null; onClose: () => void }) {
  const toast = useToast();
  return (
    <Modal title={title} open={password !== null} onClose={onClose}>
      <p className="mb-3 text-sm text-ink-soft">This password is shown only once. The user must change it at first sign-in.</p>
      {identifier && <p className="mb-1 text-sm">Login: <span className="font-medium">{identifier}</span></p>}
      <div className="flex items-center gap-2 rounded-lg bg-brand-50 px-3 py-2">
        <code className="flex-1 select-all text-base font-semibold">{password}</code>
        <button className="btn-ghost !px-2 !py-1" onClick={() => { navigator.clipboard?.writeText(password ?? "").then(() => toast("Copied"), () => toast("Copy failed", "err")); }} aria-label="Copy"><Copy className="h-4 w-4" /></button>
      </div>
      <div className="mt-4 flex justify-end"><button className="btn-primary" onClick={onClose}>Done</button></div>
    </Modal>
  );
}

export function FormActions({ onCancel, busy, label = "Save" }: { onCancel?: () => void; busy?: boolean; label?: string }) {
  return (
    <div className="flex justify-end gap-2 pt-2">
      {onCancel && <button type="button" className="btn-ghost" onClick={onCancel}>Cancel</button>}
      <button type="submit" className="btn-primary" disabled={busy}>{busy ? "Saving…" : label}</button>
    </div>
  );
}
