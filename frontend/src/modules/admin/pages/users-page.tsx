import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react';
import { Button } from '../../../ui/button';
import { Card } from '../../../ui/card';
import { ConfirmDialog } from '../../../ui/confirm-dialog';
import { PageHeader } from '../../../ui/page-header';
import { adminApi, type AppUser, type ClaudeMode, type ClaudeToken } from '../services/admin-api';
import { AdminOnly, Avatar, errorText, inputClass, Notice, Pager } from './admin-guard';

/** Five logins per page keeps the whole screen in view: no scrolling, Previous/Next instead. */
const PAGE_SIZE = 5;
const ROLE_LABEL: Record<string, string> = { admin: 'Admin', uploader: 'Team member', viewer: 'Read only' };
const ROLE_HELP: Record<string, string> = {
  uploader: 'Everything except admin pages',
  viewer: 'Read, search and ask only',
  admin: 'Everything, including Admin',
};
const MODE_LABEL: Record<ClaudeMode, string> = { shared: 'Shared Claude', own: 'Own token', off: 'Claude off' };

type Message = { kind: 'ok' | 'error'; text: string } | null;

function ModeChip({ user }: { user: AppUser }) {
  const tone = user.claude_mode === 'off' ? 'bg-[#fde7e9] text-[#a4262c]' : user.claude_mode === 'own' ? 'bg-[#e9e3f5] text-[#5c2e91]' : 'bg-[#e6f1fb] text-[#0f548c]';
  const text = user.claude_mode === 'own' ? `Own: ${user.claude_token_label ?? '?'}` : MODE_LABEL[user.claude_mode];
  return <span className={`inline-block max-w-[150px] truncate rounded-full px-2 py-0.5 text-xs font-semibold ${tone}`}>{text}</span>;
}

/** Claude choice: which Claude this person's questions use. Shared by the create form and the edit window. */
function ClaudeChoice({ mode, tokenId, tokens, onMode, onToken }: { mode: ClaudeMode; tokenId: number | null; tokens: ClaudeToken[]; onMode: (m: ClaudeMode) => void; onToken: (id: number | null) => void }) {
  return (
    <div className="grid gap-2">
      <select className={inputClass} value={mode} onChange={(e) => onMode(e.target.value as ClaudeMode)} aria-label="Claude access">
        <option value="shared">Shared Claude (the one chosen for everyone)</option>
        <option value="own">Their own saved token</option>
        <option value="off">Claude switched off</option>
      </select>
      {mode === 'own' && (
        <select className={inputClass} value={tokenId ?? ''} onChange={(e) => onToken(e.target.value ? Number(e.target.value) : null)} aria-label="Token" required>
          <option value="">Choose a saved token…</option>
          {tokens.map((token) => (
            <option key={token.id} value={token.id}>{token.label} (••••{token.hint})</option>
          ))}
        </select>
      )}
    </div>
  );
}

function Content() {
  const [users, setUsers] = useState<AppUser[] | null>(null);
  const [tokens, setTokens] = useState<ClaudeToken[]>([]);
  const [message, setMessage] = useState<Message>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(0);

  const [username, setUsername] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [role, setRole] = useState('uploader');
  const [mode, setMode] = useState<ClaudeMode>('shared');
  const [tokenId, setTokenId] = useState<number | null>(null);

  const [editing, setEditing] = useState<AppUser | null>(null);
  const [edit, setEdit] = useState({ email: '', role: 'uploader', mode: 'shared' as ClaudeMode, tokenId: null as number | null, password: '' });
  const [deleting, setDeleting] = useState<AppUser | null>(null);
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');

  const load = useCallback(async () => {
    try {
      const [list, claude] = await Promise.all([adminApi.users(), adminApi.claude()]);
      setUsers(list.items);
      setTokens(claude.tokens);
    } catch (error) {
      setMessage({ kind: 'error', text: errorText(error) });
    }
  }, []);
  useEffect(() => {
    void load();
  }, [load]);

  async function run(key: string, action: () => Promise<string | void>) {
    setBusy(key);
    setMessage(null);
    try {
      const text = await action();
      if (text) setMessage({ kind: 'ok', text });
      await load();
    } catch (error) {
      setMessage({ kind: 'error', text: errorText(error) });
    } finally {
      setBusy(null);
    }
  }

  const filtered = useMemo(() => {
    const needle = search.trim().toLowerCase();
    if (!users) return [];
    return needle ? users.filter((u) => [u.username, u.email ?? '', ROLE_LABEL[u.role], MODE_LABEL[u.claude_mode], u.claude_token_label ?? ''].some((v) => v.toLowerCase().includes(needle))) : users;
  }, [users, search]);
  const pages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const shown = filtered.slice(page * PAGE_SIZE, page * PAGE_SIZE + PAGE_SIZE);
  useEffect(() => {
    if (page >= pages) setPage(pages - 1);
  }, [page, pages]);

  function create(event: FormEvent) {
    event.preventDefault();
    void run('create', async () => {
      const made = username.trim();
      await adminApi.createUser({ username: made, password, role, email: email.trim(), claude_mode: mode, claude_token_id: mode === 'own' ? tokenId : null });
      setUsername('');
      setEmail('');
      setPassword('');
      setMode('shared');
      setTokenId(null);
      setSearch('');
      setPage(0); // the new login is first in the list
      return `Login "${made}" created. Give them the username (or Gmail) and the password.`;
    });
  }

  function changeOwn(event: FormEvent) {
    event.preventDefault();
    void run('own', async () => {
      await adminApi.changeOwnPassword(current, next);
      setCurrent('');
      setNext('');
      return 'Your password was changed. Use the new one next time you sign in.';
    });
  }

  function openEdit(user: AppUser) {
    setEditing(user);
    setEdit({ email: user.email ?? '', role: user.role, mode: user.claude_mode, tokenId: user.claude_token_id, password: '' });
  }

  function saveEdit(event: FormEvent) {
    event.preventDefault();
    if (!editing) return;
    const target = editing;
    setEditing(null);
    void run(`e${target.username}`, async () => {
      await adminApi.updateUser(target.username, {
        email: edit.email.trim(),
        role: edit.role,
        claude_mode: edit.mode,
        claude_token_id: edit.mode === 'own' ? edit.tokenId : null,
        ...(edit.password ? { password: edit.password } : {}),
      });
      return `${target.username} updated.`;
    });
  }

  return (
    <div className="flex h-full min-h-0 flex-col gap-3">
      <PageHeader title="Users" subtitle="Create logins, choose their Claude, keep it tidy" />
      <Notice message={message} />

      <div className="grid shrink-0 gap-3 lg:grid-cols-[2fr_1fr]">
        <Card title="Create a login">
          <form onSubmit={create} className="grid gap-x-3 gap-y-2 md:grid-cols-3">
            <label className="text-xs font-semibold text-[#424242]">
              Username
              <input className={`${inputClass} mt-1 font-normal`} value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="off" maxLength={64} required />
            </label>
            <label className="text-xs font-semibold text-[#424242]">
              Gmail (can also be used to sign in)
              <input className={`${inputClass} mt-1 font-normal`} type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="name@gmail.com" autoComplete="off" />
            </label>
            <label className="text-xs font-semibold text-[#424242]">
              Password (8+ characters)
              <input className={`${inputClass} mt-1 font-normal`} type="text" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="off" minLength={8} required />
            </label>
            <label className="text-xs font-semibold text-[#424242]">
              Access
              <select className={`${inputClass} mt-1 font-normal`} value={role} onChange={(e) => setRole(e.target.value)}>
                <option value="uploader">Team member</option>
                <option value="viewer">Read only</option>
                <option value="admin">Admin</option>
              </select>
              <span className="mt-0.5 block text-[11px] font-normal text-[#616161]">{ROLE_HELP[role]}</span>
            </label>
            <div className="text-xs font-semibold text-[#424242] md:col-span-1">
              Claude
              <div className="mt-1 font-normal">
                <ClaudeChoice mode={mode} tokenId={tokenId} tokens={tokens} onMode={setMode} onToken={setTokenId} />
              </div>
            </div>
            <div className="flex items-end">
              <Button type="submit" className="w-full" disabled={busy !== null || !username.trim() || password.length < 8 || (mode === 'own' && tokenId === null)}>
                {busy === 'create' ? 'Creating...' : 'Create login'}
              </Button>
            </div>
          </form>
        </Card>

        <Card title="Your admin password">
          <form onSubmit={changeOwn} className="grid gap-2">
            <input className={inputClass} type="password" value={current} onChange={(e) => setCurrent(e.target.value)} placeholder="Current password" autoComplete="current-password" required />
            <input className={inputClass} type="password" value={next} onChange={(e) => setNext(e.target.value)} placeholder="New password (8+ characters)" autoComplete="new-password" minLength={8} required />
            <Button type="submit" variant="secondary" disabled={busy !== null || !current || next.length < 8}>{busy === 'own' ? 'Saving...' : 'Change password'}</Button>
          </form>
        </Card>
      </div>

      <Card
        fill
        className="min-h-0 flex-1"
        title="Team logins"
        actions={
          <input
            className={`${inputClass} !w-64`}
            type="search"
            value={search}
            onChange={(e) => { setSearch(e.target.value); setPage(0); }}
            placeholder="Search name, Gmail, role, Claude…"
            aria-label="Search logins"
          />
        }
      >
        <div className="flex h-full min-h-0 flex-col gap-2">
          <div className="min-h-0 flex-1 overflow-hidden">
            {!users ? (
              <p className="text-sm text-[#616161]">Loading...</p>
            ) : shown.length === 0 ? (
              <p className="text-sm text-[#616161]">{search ? 'No login matches your search.' : 'No logins yet.'}</p>
            ) : (
              <table className="w-full text-left text-sm">
                <thead className="text-xs uppercase tracking-wide text-[#616161]">
                  <tr>
                    <th className="pb-2 pr-3">Login</th>
                    <th className="pb-2 pr-3">Access</th>
                    <th className="pb-2 pr-3">Claude</th>
                    <th className="pb-2 pr-3">State</th>
                    <th className="pb-2 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {shown.map((user, index) => {
                    const editable = user.source === 'app';
                    const fresh = page === 0 && index === 0 && editable;
                    return (
                      <tr key={user.username} className="h-[52px] border-t border-[#f3f2f1] align-middle">
                        <td className="pr-3">
                          <div className="flex items-center gap-3">
                            <Avatar name={user.username} />
                            <div className="min-w-0">
                              <p className="truncate font-medium text-[#242424]">
                                {user.username}
                                {fresh && <span className="ml-2 rounded bg-[#dff6dd] px-1.5 py-0.5 text-[10px] font-semibold uppercase text-[#0e700e]">Newest</span>}
                              </p>
                              <p className="truncate text-xs text-[#616161]">{user.email ?? (editable ? 'No Gmail added' : 'Set in the server file')}</p>
                            </div>
                          </div>
                        </td>
                        <td className="pr-3">{ROLE_LABEL[user.role]}</td>
                        <td className="pr-3"><ModeChip user={user} /></td>
                        <td className="pr-3">{user.disabled ? <span className="text-xs font-semibold text-[#a4262c]">Disabled</span> : <span className="text-xs font-semibold text-[#0e700e]">Active</span>}</td>
                        <td>
                          {editable ? (
                            <div className="flex justify-end gap-1.5">
                              <Button variant="secondary" className="!min-h-8 !px-3" disabled={busy !== null} onClick={() => openEdit(user)}>Edit</Button>
                              <Button variant="secondary" className="!min-h-8 !px-3" disabled={busy !== null} onClick={() => run(`x${user.username}`, async () => { await adminApi.updateUser(user.username, { disabled: !user.disabled }); return user.disabled ? `${user.username} can sign in again.` : `${user.username} is blocked from signing in.`; })}>
                                {user.disabled ? 'Enable' : 'Disable'}
                              </Button>
                              <Button variant="danger" className="!min-h-8 !px-3" disabled={busy !== null} onClick={() => setDeleting(user)}>Delete</Button>
                            </div>
                          ) : (
                            <p className="text-right text-xs text-[#a19f9d]">Read-only</p>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            )}
          </div>
          <Pager page={page} pages={pages} total={filtered.length} onPage={setPage} />
        </div>
      </Card>

      {editing && (
        <div className="fixed inset-0 z-40 flex items-center justify-center bg-black/30 p-4" role="dialog" aria-modal="true" aria-label={`Edit ${editing.username}`}>
          <form onSubmit={saveEdit} className="w-full max-w-md rounded-lg bg-white p-5 shadow-xl">
            <div className="flex items-center gap-3">
              <Avatar name={editing.username} size={40} />
              <div>
                <h2 className="text-base font-semibold text-[#242424]">Edit {editing.username}</h2>
                <p className="text-xs text-[#616161]">Leave the password empty to keep the current one.</p>
              </div>
            </div>
            <div className="mt-4 grid gap-3">
              <label className="text-xs font-semibold text-[#424242]">
                Gmail
                <input className={`${inputClass} mt-1 font-normal`} type="email" value={edit.email} onChange={(e) => setEdit({ ...edit, email: e.target.value })} placeholder="name@gmail.com" />
              </label>
              <label className="text-xs font-semibold text-[#424242]">
                Access
                <select className={`${inputClass} mt-1 font-normal`} value={edit.role} onChange={(e) => setEdit({ ...edit, role: e.target.value })}>
                  <option value="uploader">Team member</option>
                  <option value="viewer">Read only</option>
                  <option value="admin">Admin</option>
                </select>
              </label>
              <div className="text-xs font-semibold text-[#424242]">
                Claude
                <div className="mt-1 font-normal">
                  <ClaudeChoice mode={edit.mode} tokenId={edit.tokenId} tokens={tokens} onMode={(m) => setEdit({ ...edit, mode: m })} onToken={(id) => setEdit({ ...edit, tokenId: id })} />
                </div>
              </div>
              <label className="text-xs font-semibold text-[#424242]">
                New password
                <input className={`${inputClass} mt-1 font-normal`} type="text" value={edit.password} onChange={(e) => setEdit({ ...edit, password: e.target.value })} placeholder="Leave empty to keep" autoComplete="off" minLength={8} />
              </label>
            </div>
            <div className="mt-5 flex justify-end gap-2">
              <Button variant="secondary" onClick={() => setEditing(null)}>Cancel</Button>
              <Button type="submit" disabled={(edit.mode === 'own' && edit.tokenId === null) || (edit.password !== '' && edit.password.length < 8)}>Save changes</Button>
            </div>
          </form>
        </div>
      )}

      {deleting && (
        <ConfirmDialog
          title={`Delete ${deleting.username}?`}
          message="This login stops working at once. Their saved work stays."
          confirmLabel="Delete"
          busy={busy !== null}
          onCancel={() => setDeleting(null)}
          onConfirm={() => {
            const target = deleting;
            setDeleting(null);
            void run(`d${target.username}`, async () => { await adminApi.deleteUser(target.username); return `${target.username} deleted.`; });
          }}
        />
      )}
    </div>
  );
}

export function UsersPage() {
  return (
    <AdminOnly>
      <Content />
    </AdminOnly>
  );
}
