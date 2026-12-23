import { FormEvent, useState } from "react";
import { Navigate } from "react-router-dom";
import { GraduationCap } from "lucide-react";
import { useAuth } from "@/lib/auth";
import { errorMessage } from "@/lib/api";
import { ErrorBox } from "@/components/ui";

export default function Login() {
  const { me, login } = useAuth();
  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  if (me) return <Navigate to="/" replace />;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true); setError("");
    try { await login(identifier, password); } catch (err) { setError(errorMessage(err)); } finally { setBusy(false); }
  }

  return (
    <div className="grid min-h-screen md:grid-cols-2">
      <div className="hidden flex-col justify-between bg-brand-900 p-12 text-white md:flex">
        <GraduationCap className="h-10 w-10 text-amber-500" />
        <div>
          <h1 className="font-display text-4xl leading-tight">Every child, every day,<br />in one place.</h1>
          <p className="mt-4 max-w-sm text-white/70">Attendance, timetables, report cards and fees for LKG to Grade 5.</p>
        </div>
        <p className="text-xs text-white/40">School ERP</p>
      </div>
      <div className="flex items-center justify-center p-6">
        <form onSubmit={submit} className="w-full max-w-sm space-y-4">
          <h2 className="font-display text-2xl text-brand-900">Sign in</h2>
          {error && <ErrorBox message={error} />}
          <div><label className="label" htmlFor="id">Email or phone</label>
            <input id="id" className="input" value={identifier} onChange={(e) => setIdentifier(e.target.value)} autoComplete="username" required /></div>
          <div><label className="label" htmlFor="pw">Password</label>
            <input id="pw" type="password" className="input" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" required /></div>
          <button className="btn-primary w-full" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
        </form>
      </div>
    </div>
  );
}
