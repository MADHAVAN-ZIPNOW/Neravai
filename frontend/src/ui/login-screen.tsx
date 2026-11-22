import { useState, type FormEvent, type ReactNode } from 'react';
import { apiRequest, errorMessage } from '../lib/api-client';
import { clearCredentials } from '../lib/auth-store';
import { useAuth } from '../hooks/use-auth';
import { LawScene } from './law-scene';
import { WordCycle } from './word-cycle';

const INPUT_CLASS =
  'min-h-12 w-full rounded-lg border border-slate-300 bg-white px-4 text-base text-slate-900 shadow-sm placeholder:text-slate-400 focus:border-blue-700';

function LeftPanel() {
  return (
    <section aria-hidden="true" className="relative hidden min-h-0 flex-col items-center justify-between overflow-hidden bg-[#0f2a43] px-10 py-10 text-white lg:flex">
      <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_30%_20%,rgba(255,153,51,0.18),transparent_55%),radial-gradient(circle_at_80%_90%,rgba(19,136,8,0.22),transparent_50%)]" />
      <div className="relative w-full text-center">
        <p className="text-left text-sm font-semibold uppercase tracking-[0.2em] text-amber-300">Lawyer AI</p>
        <p lang="ta" className="mt-3 text-4xl font-bold leading-tight text-amber-200 drop-shadow">வாய்மையே வெல்லும்</p>
        <p className="mt-1 text-xs uppercase tracking-[0.25em] text-slate-300">Truth alone triumphs</p>
      </div>
      <div className="relative flex min-h-0 w-full flex-1 items-center justify-center py-4">
        <LawScene />
      </div>
      <div className="relative">
        <WordCycle />
      </div>
    </section>
  );
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="block text-sm font-medium text-slate-800">
      {label}
      <div className="mt-1">{children}</div>
    </label>
  );
}

export function LoginScreen() {
  const { login } = useAuth();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [visible, setVisible] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    login({ username, password });
    try {
      await apiRequest('/api/me');
    } catch (caught) {
      clearCredentials();
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid h-screen grid-cols-1 overflow-hidden lg:grid-cols-[1.1fr_1fr]">
      <LeftPanel />
      <main className="flex min-h-0 items-center justify-center overflow-y-auto bg-gradient-to-br from-white via-slate-50 to-blue-50 p-6">
        <form onSubmit={handleSubmit} className="w-full max-w-md">
          <div className="flex h-1.5 w-24 overflow-hidden rounded-full">
            <span className="flex-1 bg-[#ff9933]" />
            <span className="flex-1 border-y border-slate-200 bg-white" />
            <span className="flex-1 bg-[#138808]" />
          </div>
          <h1 className="mt-5 text-3xl font-bold tracking-tight text-slate-900">Welcome back</h1>
          <p className="mt-2 text-base text-slate-600">Sign in to your legal workspace: petition drafting, ingestion and search.</p>
          <div className="mt-8 space-y-5">
            <Field label="Username">
              <input className={INPUT_CLASS} value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" placeholder="Enter your username" required />
            </Field>
            <Field label="Password">
              <div className="flex gap-2">
                <input className={INPUT_CLASS} type={visible ? 'text' : 'password'} value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" placeholder="Enter your password" required />
                <button type="button" onClick={() => setVisible((v) => !v)} aria-pressed={visible} className="min-h-12 shrink-0 rounded-lg border border-slate-300 bg-white px-3 text-sm font-medium text-slate-700 hover:bg-slate-50">
                  {visible ? 'Hide' : 'Show'}
                </button>
              </div>
            </Field>
          </div>
          {error && (
            <p role="alert" className="mt-5 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
              {error}
            </p>
          )}
          <button type="submit" disabled={busy} className="mt-8 min-h-12 w-full rounded-lg bg-[#0f2a43] px-4 text-base font-semibold text-white shadow-md transition hover:bg-[#16375a] disabled:opacity-60">
            {busy ? <span className="inline-flex items-center justify-center gap-2.5"><span aria-hidden className="h-4 w-4 animate-spin rounded-full border-2 border-white/40 border-t-white" />Signing in…</span> : 'Sign in'}
          </button>
          <p className="mt-6 text-center text-xs text-slate-500">Use only the account given to you. Draft petitions are for advocate review.</p>
        </form>
      </main>
    </div>
  );
}
