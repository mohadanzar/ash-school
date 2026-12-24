import { useEffect, useState } from "react";

/** Reminds devs to use one Vite port in every browser (5173 vs 5174 mismatch causes stale themes). */
export default function DevUrlHint() {
  const [show, setShow] = useState(false);
  useEffect(() => {
    if (!import.meta.env.DEV) return;
    const port = window.location.port;
    const key = "erp.dev_port_hint";
    const seen = sessionStorage.getItem(key);
    if (!seen && port) {
      sessionStorage.setItem(key, port);
      return;
    }
    if (seen && seen !== port) setShow(true);
  }, []);

  if (!show) return null;
  return (
    <div className="fixed bottom-4 left-4 right-4 z-[100] rounded-lg border border-amber-500/40 bg-amber-50 px-4 py-3 text-sm text-amber-950 shadow-lg md:left-auto md:max-w-md">
      <strong>Use one app URL in every browser.</strong>
      <p className="mt-1 text-xs">
        This tab is on port <code className="font-mono">{window.location.port}</code>. Another window may be on a different port with old
        code. Close extra <code className="font-mono">npm run dev</code> terminals and open only{" "}
        <code className="font-mono">{window.location.origin}</code> in Chrome.
      </p>
      <button type="button" className="mt-2 text-xs font-medium underline" onClick={() => setShow(false)}>
        Dismiss
      </button>
    </div>
  );
}