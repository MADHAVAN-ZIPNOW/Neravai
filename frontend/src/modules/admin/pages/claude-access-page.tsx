import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react';
import { Button } from '../../../ui/button';
import { Card } from '../../../ui/card';
import { ConfirmDialog } from '../../../ui/confirm-dialog';
import { PageHeader } from '../../../ui/page-header';
import { adminApi, type AppUser, type ClaudeStatus, type ClaudeToken } from '../services/admin-api';
import { AdminOnly, Avatar, errorText, inputClass, Notice, Pager } from './admin-guard';

/** Three account cards per page and five people in the access list: the page always fits the screen, Previous/Next do the rest. */
const CARDS_PER_PAGE = 3;
const PEOPLE_PER_PAGE = 5;

type Message = { kind: 'ok' | 'error'; text: string } | null;

function when(value: string | null): string {
  return value ? new Date(value).toLocaleString() : 'never';
}

function Health({ token }: { token: ClaudeToken }) {
  if (token.last_test_ok === null) return <span className="rounded-full bg-[#f3f2f1] px-2 py-0.5 text-xs font-semibold text-[#616161]">Not tested</span>;
  return token.last_test_ok
    ? <span className="rounded-full bg-[#dff6dd] px-2 py-0.5 text-xs font-semibold text-[#0e700e]">● Healthy</span>
    : <span className="rounded-full bg-[#fde7e9] px-2 py-0.5 text-xs font-semibold text-[#a4262c]">● Needs attention</span>;
}

function Content() {
  const [status, setStatus] = useState<ClaudeStatus | null>(null);
  const [users, setUsers] = useState<AppUser[]>([]);
  const [message, setMessage] = useState<Message>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [cardPage, setCardPage] = useState(0);
  const [peoplePage, setPeoplePage] = useState(0);
  const [search, setSearch] = useState('');
  const [label, setLabel] = useState('');
  const [token, setToken] = useState('');
  const [adding, setAdding] = useState(false);
  const [removing, setRemoving] = useState<ClaudeToken | null>(null);

  const load = useCallback(async () => {
    try {
      const [claude, list] = await Promise.all([adminApi.claude(), adminApi.users()]);
      setStatus(claude);
      setUsers(list.items);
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

  const tokens = status?.tokens ?? [];
  // the cards, plus one last "add a person" card, three to a page
  const slots = tokens.length + 1;
  const cardPages = Math.max(1, Math.ceil(slots / CARDS_PER_PAGE));
  const visible = Array.from({ length: slots }, (_, i) => i).slice(cardPage * CARDS_PER_PAGE, cardPage * CARDS_PER_PAGE + CARDS_PER_PAGE);

  const people = useMemo(() => {
    const needle = search.trim().toLowerCase();
    const app = users.filter((u) => u.source === 'app');
    return needle ? app.filter((u) => `${u.username} ${u.email ?? ''}`.toLowerCase().includes(needle)) : app;
  }, [users, search]);
  const peoplePages = Math.max(1, Math.ceil(people.length / PEOPLE_PER_PAGE));
  const shownPeople = people.slice(peoplePage * PEOPLE_PER_PAGE, peoplePage * PEOPLE_PER_PAGE + PEOPLE_PER_PAGE);
  useEffect(() => {
    if (peoplePage >= peoplePages) setPeoplePage(peoplePages - 1);
  }, [peoplePage, peoplePages]);

  function add(event: FormEvent) {
    event.preventDefault();
    void run('add', async () => {
      await adminApi.addToken(label.trim(), token.trim());
      setLabel('');
      setToken('');
      setAdding(false);
      setCardPage(Math.floor(tokens.length / CARDS_PER_PAGE)); // lands on the page that shows the new card
      return 'Saved. Press Test to check it, then Use for everyone.';
    });
  }

  const addCard = (
    <div key="add" className="flex min-h-0 flex-col justify-center rounded-lg border-2 border-dashed border-[#c8c6c4] bg-white/60 p-4">
      {!adding ? (
        <button type="button" onClick={() => setAdding(true)} className="flex flex-col items-center gap-2 text-[#0f6cbd] hover:text-[#115ea3]">
          <span className="flex h-10 w-10 items-center justify-center rounded-full bg-[#e6f1fb] text-2xl leading-none">+</span>
          <span className="text-sm font-semibold">Add a person's Claude</span>
          <span className="text-xs text-[#616161]">Paste the token from claude setup-token</span>
        </button>
      ) : (
        <form onSubmit={add} className="grid gap-2">
          <input className={inputClass} value={label} onChange={(e) => setLabel(e.target.value)} placeholder="Person's name" maxLength={80} required autoFocus />
          <input className={`${inputClass} font-mono`} type="password" autoComplete="off" value={token} onChange={(e) => setToken(e.target.value)} placeholder="Token  sk-ant-oat01-…" minLength={20} required />
          <div className="flex gap-2">
            <Button type="submit" className="flex-1" disabled={busy !== null || !label.trim() || token.trim().length < 20}>{busy === 'add' ? 'Saving…' : 'Save'}</Button>
            <Button variant="secondary" onClick={() => { setAdding(false); setLabel(''); setToken(''); }}>Cancel</Button>
          </div>
          <p className="text-[11px] text-[#616161]">Stored encrypted. Never shown again: only the last four characters.</p>
        </form>
      )}
    </div>
  );

  return (
    <div className="flex h-full min-h-0 flex-col gap-3">
      <PageHeader title="Claude access" subtitle="Whose Claude the app uses, and who is allowed to use it" />

      <div className="flex shrink-0 flex-wrap items-center gap-3 rounded-lg border border-[#c7e0f4] bg-gradient-to-r from-[#eff6fc] to-white px-4 py-2.5 text-sm text-[#0f548c]">
        <span className="relative flex h-2.5 w-2.5"><span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-[#13a10e] opacity-60" /><span className="relative inline-flex h-2.5 w-2.5 rounded-full bg-[#13a10e]" /></span>
        <span>Right now everyone who uses the shared Claude is on <strong>{status?.using ?? '…'}</strong>'s account.</span>
        {status && status.active_id !== null && (
          <Button variant="secondary" className="ml-auto !min-h-8" disabled={busy !== null} onClick={() => run('default', async () => { await adminApi.useDefault(); return 'Back to the server default.'; })}>
            Use server default instead
          </Button>
        )}
      </div>
      <Notice message={message} />

      <div className="grid min-h-0 flex-1 gap-3 lg:grid-cols-[3fr_2fr]">
        <div className="flex min-h-0 flex-col gap-2">
          <div className="grid min-h-0 flex-1 auto-rows-fr gap-3 md:grid-cols-3">
            {visible.map((index) => {
              if (index === tokens.length) return addCard;
              const item = tokens[index];
              return (
                <section key={item.id} className={`flex min-h-0 flex-col gap-2 rounded-lg border bg-white p-4 shadow-[0_1px_2px_rgba(0,0,0,0.06)] ${item.active ? 'border-[#0f6cbd] ring-1 ring-[#0f6cbd]' : 'border-[#e1dfdd]'}`}>
                  <div className="flex items-center gap-3">
                    <Avatar name={item.label} size={40} />
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-sm font-semibold text-[#242424]">{item.label}</p>
                      <p className="font-mono text-xs text-[#616161]">••••{item.hint}</p>
                    </div>
                    <Health token={item} />
                  </div>
                  <dl className="grid grid-cols-2 gap-2 text-xs text-[#616161]">
                    <div><dt>Last test</dt><dd className="font-semibold text-[#242424]">{when(item.last_test_at)}</dd></div>
                    <div><dt>Own users</dt><dd className="font-semibold text-[#242424]">{item.own_users} {item.own_users === 1 ? 'person' : 'people'}</dd></div>
                  </dl>
                  {item.last_test_ok === false && item.last_test_note && <p className="text-xs text-[#a4262c]">{item.last_test_note}</p>}
                  <div className="mt-auto grid gap-2">
                    {item.active
                      ? <button type="button" disabled className="min-h-9 rounded bg-[#e1dfdd] text-sm font-semibold text-[#616161]">In use by everyone</button>
                      : <Button disabled={busy !== null} onClick={() => run(`a${item.id}`, async () => { await adminApi.activate(item.id); return `Everyone now uses ${item.label}'s Claude.`; })}>Use for everyone</Button>}
                    <div className="flex gap-2">
                      <Button variant="secondary" className="flex-1 !min-h-8" disabled={busy !== null} onClick={() => run(`t${item.id}`, async () => { const r = await adminApi.testToken(item.id); return `${item.label}: ${r.note}`; })}>
                        {busy === `t${item.id}` ? 'Testing…' : 'Test'}
                      </Button>
                      <Button variant="danger" className="!min-h-8" disabled={busy !== null} onClick={() => setRemoving(item)}>Remove</Button>
                    </div>
                  </div>
                </section>
              );
            })}
          </div>
          <Pager page={cardPage} pages={cardPages} total={tokens.length} onPage={setCardPage} />
        </div>

        <Card fill title="Who can use Claude" actions={<span className="text-xs text-[#616161]">You decide per person</span>}>
          <div className="flex h-full min-h-0 flex-col gap-2">
            <input className={inputClass} type="search" value={search} onChange={(e) => { setSearch(e.target.value); setPeoplePage(0); }} placeholder="Search people…" aria-label="Search people" />
            <ul className="min-h-0 flex-1 divide-y divide-[#f3f2f1] overflow-hidden">
              {shownPeople.length === 0 && <li className="py-3 text-sm text-[#616161]">{users.some((u) => u.source === 'app') ? 'No one matches.' : 'No logins created yet. Create them on the Users page.'}</li>}
              {shownPeople.map((person) => {
                const allowed = person.claude_mode !== 'off';
                return (
                  <li key={person.username} className="flex h-[54px] items-center gap-3">
                    <Avatar name={person.username} size={32} />
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-sm font-medium text-[#242424]">{person.username}</p>
                      <p className="truncate text-xs text-[#616161]">{person.claude_mode === 'own' ? `Own token: ${person.claude_token_label ?? '?'}` : person.claude_mode === 'off' ? 'Claude is switched off' : 'Uses the shared Claude'}</p>
                    </div>
                    <button
                      type="button"
                      role="switch"
                      aria-checked={allowed}
                      aria-label={`${allowed ? 'Block' : 'Allow'} Claude for ${person.username}`}
                      disabled={busy !== null}
                      onClick={() => run(`m${person.username}`, async () => {
                        await adminApi.updateUser(person.username, { claude_mode: allowed ? 'off' : 'shared', claude_token_id: null });
                        return allowed ? `Claude is now off for ${person.username}.` : `${person.username} can use the shared Claude.`;
                      })}
                      className={`relative h-6 w-11 shrink-0 rounded-full transition-colors disabled:opacity-50 ${allowed ? 'bg-[#107c10]' : 'bg-[#c8c6c4]'}`}
                    >
                      <span className={`absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition-all ${allowed ? 'left-[22px]' : 'left-0.5'}`} />
                    </button>
                  </li>
                );
              })}
            </ul>
            <Pager page={peoplePage} pages={peoplePages} total={people.length} onPage={setPeoplePage} />
          </div>
        </Card>
      </div>

      {removing && (
        <ConfirmDialog
          title="Remove this token?"
          message={`${removing.label}'s token will be deleted${removing.active ? ' and everyone goes back to the server default' : ''}${removing.own_users ? `. ${removing.own_users} people using it as their own fall back to the shared Claude` : ''}.`}
          confirmLabel="Remove"
          busy={busy !== null}
          onCancel={() => setRemoving(null)}
          onConfirm={() => {
            const item = removing;
            setRemoving(null);
            void run(`d${item.id}`, async () => { await adminApi.deleteToken(item.id); return 'Token removed.'; });
          }}
        />
      )}
    </div>
  );
}

export function ClaudeAccessPage() {
  return (
    <AdminOnly>
      <Content />
    </AdminOnly>
  );
}
