import { useState, type FormEvent } from 'react';
import { apiRequest, errorMessage } from '../lib/api-client';
import { clearCredentials } from '../lib/auth-store';
import { useAuth } from '../hooks/use-auth';
import { Button } from './button';

export function LoginScreen() {
  const { login } = useAuth();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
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

  const inputClass = 'mt-1 min-h-11 w-full rounded-md border border-slate-300 px-3 text-sm';

  return (
    <div className="flex h-screen items-center justify-center overflow-hidden p-4">
      <form onSubmit={handleSubmit} className="w-full max-w-sm rounded-lg border border-slate-200 bg-white p-6 shadow-sm">
        <h1 className="text-xl font-semibold text-slate-900">Lawyer AI Operations</h1>
        <p className="mt-1 text-sm text-slate-600">Sign in to monitor ingestion.</p>
        <label className="mt-5 block text-sm font-medium text-slate-800">
          Username
          <input className={inputClass} value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" required />
        </label>
        <label className="mt-4 block text-sm font-medium text-slate-800">
          Password
          <input
            className={inputClass}
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete="current-password"
            required
          />
        </label>
        {error && (
          <p role="alert" className="mt-4 line-clamp-3 break-words text-sm text-red-700">
            {error}
          </p>
        )}
        <Button type="submit" className="mt-6 w-full" disabled={busy}>
          {busy ? 'Signing in…' : 'Sign in'}
        </Button>
      </form>
    </div>
  );
}
