import { useEffect, useState, type FormEvent } from 'react';
import { errorMessage } from '../../../lib/api-client';
import type { DesktopBridge, DesktopEntry, DesktopFile } from '../../../lib/desktop-bridge';
import { Modal } from '../../../ui/modal';
import { rankDesktopFiles } from '../services/desktop-files-api';

const PAGE_SIZE = 7;

interface Row {
  name: string;
  path: string;
  isDir: boolean;
  detail: string;
}

interface DesktopFilesProps {
  bridge: DesktopBridge;
  onPick: (path: string) => void;
  onClose: () => void;
  /** A request typed in the chat ("find the writ petition file on my PC"): searched as soon as the dialog opens. */
  initialQuery?: string;
}

const fromEntry = (e: DesktopEntry): Row => ({ name: e.name, path: e.path, isDir: e.isDir, detail: e.isDir ? 'Folder' : e.modified.slice(0, 10) });
const fromFile = (f: DesktopFile): Row => ({ name: f.name, path: f.path, isDir: false, detail: `${f.folder || 'top folder'} · ${f.modified.slice(0, 10)}` });

/** Folders on this PC (desktop app only): browse the added folders, or describe the file and let the AI find it. */
export function DesktopFiles({ bridge, onPick, onClose, initialQuery }: DesktopFilesProps) {
  const [roots, setRoots] = useState<string[]>([]);
  const [rows, setRows] = useState<Row[]>([]);
  const [dir, setDir] = useState<string | null>(null);
  const [query, setQuery] = useState('');
  const [useAi, setUseAi] = useState(true);
  const [heading, setHeading] = useState('Your folders');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [page, setPage] = useState(0);

  function show(next: Row[], title: string) {
    setRows(next);
    setHeading(title);
    setPage(0);
  }

  async function run(task: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try { await task(); } catch (e) { setError(errorMessage(e)); } finally { setBusy(false); }
  }

  const showRoots = (list: string[]) => show(list.map((p) => ({ name: p, path: p, isDir: true, detail: 'Added folder' })), 'Your folders');
  const open = (target: string) => run(async () => { setDir(target); show((await bridge.listFolder(target)).map(fromEntry), target); });

  useEffect(() => {
    void run(async () => {
      const list = await bridge.folders();
      setRoots(list);
      showRoots(list);
      if (initialQuery && list.length) {
        setQuery(initialQuery);
        await doSearch(initialQuery, true);
      }
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const addFolder = () => run(async () => {
    const added = await bridge.pickFolder();
    if (!added) return;
    const list = await bridge.folders();
    setRoots(list);
    setDir(added);
    show((await bridge.listFolder(added)).map(fromEntry), added);
  });

  const removeFolder = (target: string) => run(async () => { const list = await bridge.removeFolder(target); setRoots(list); setDir(null); showRoots(list); });

  const doSearch = (text: string, ai: boolean) =>
    run(async () => {
      let found: DesktopFile[];
      if (ai) {
        const candidates = await bridge.fileCandidates(text);
        found = candidates.length ? await rankDesktopFiles(text, candidates) : [];
      } else {
        found = await bridge.searchFiles(text);
      }
      show(found.map(fromFile), found.length ? `Found for "${text}"` : `Nothing found for "${text}"`);
    });

  const search = (event: FormEvent) => {
    event.preventDefault();
    const text = query.trim();
    if (text) void doSearch(text, useAi);
  };

  const pick = (row: Row) => {
    if (row.isDir) { void open(row.path); return; }
    onPick(row.path);
    onClose();
  };

  const parent = dir && !roots.includes(dir) ? dir.replace(/[\\/][^\\/]+$/, '') : null;
  const pages = Math.max(1, Math.ceil(rows.length / PAGE_SIZE));
  const visible = rows.slice(page * PAGE_SIZE, page * PAGE_SIZE + PAGE_SIZE);

  return (
    <Modal title="Files on this computer" onClose={onClose}>
      <div className="flex h-full min-h-0 flex-col gap-3 p-4 text-sm">
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" onClick={() => void addFolder()} disabled={busy}
            className="min-h-9 rounded bg-[#0078d4] px-4 font-semibold text-white hover:bg-[#106ebe] disabled:opacity-50">Add folder</button>
          <button type="button" onClick={() => { setDir(null); showRoots(roots); }} disabled={busy || !roots.length}
            className="min-h-9 rounded border border-[#c8c6c4] px-3 hover:bg-[#f3f2f1] disabled:opacity-40">All folders</button>
          {dir && roots.includes(dir) && (
            <button type="button" onClick={() => void removeFolder(dir)} disabled={busy}
              className="min-h-9 rounded border border-[#c8c6c4] px-3 text-[#a4262c] hover:bg-[#fde7e9]">Remove this folder</button>
          )}
        </div>

        <form onSubmit={search} className="flex flex-wrap items-center gap-2">
          <input value={query} onChange={(e) => setQuery(e.target.value)} disabled={busy || !roots.length} maxLength={200}
            placeholder={useAi ? 'Describe the file, e.g. "Ravi bail petition from November"' : 'Type part of the file name'}
            className="min-h-9 min-w-0 flex-1 rounded border border-[#c8c6c4] px-3 outline-none focus:border-[#0078d4]" aria-label="Find a file" />
          <button type="submit" disabled={busy || !query.trim() || !roots.length}
            className="min-h-9 rounded border border-[#0078d4] px-4 font-semibold text-[#0078d4] hover:bg-[#eff6fc] disabled:opacity-40">Find</button>
          <label className="flex items-center gap-1.5 text-xs text-[#605e5c]">
            <input type="checkbox" checked={useAi} onChange={(e) => setUseAi(e.target.checked)} />
            Ask AI (sends file names only)
          </label>
        </form>

        <div className="flex items-center gap-2 text-xs font-semibold text-[#605e5c]">
          {parent && <button type="button" onClick={() => void open(parent)} className="underline">← Up</button>}
          <span className="min-w-0 flex-1 truncate">{busy ? 'Working…' : heading}</span>
        </div>

        <ul className="min-h-0 flex-1 divide-y divide-[#edebe9] overflow-hidden rounded border border-[#e1dfdd]">
          {visible.map((row) => (
            <li key={row.path}>
              <button type="button" onClick={() => pick(row)} className="flex w-full items-center gap-3 px-3 py-2 text-left hover:bg-[#f3f2f1]">
                <span aria-hidden>{row.isDir ? '📁' : '📄'}</span>
                <span className="min-w-0 flex-1 truncate font-medium text-[#201f1e]">{row.name}</span>
                <span className="max-w-[45%] shrink-0 truncate text-xs text-[#605e5c]">{row.detail}</span>
              </button>
            </li>
          ))}
          {!visible.length && !busy && (
            <li className="px-3 py-6 text-center text-[#605e5c]">{roots.length ? 'Nothing to show here.' : 'Add a folder to begin. Lawyer AI can only see folders you add.'}</li>
          )}
        </ul>

        <div className="flex items-center justify-between text-xs text-[#605e5c]">
          <span>{error ? <span className="text-[#d13438]" role="alert">{error}</span> : 'Click a file to add its text to your message.'}</span>
          <span className="flex items-center gap-2">
            <button type="button" disabled={page === 0} onClick={() => setPage(page - 1)} className="rounded border border-[#c8c6c4] px-2 py-1 disabled:opacity-40">Prev</button>
            {page + 1} / {pages}
            <button type="button" disabled={page + 1 >= pages} onClick={() => setPage(page + 1)} className="rounded border border-[#c8c6c4] px-2 py-1 disabled:opacity-40">Next</button>
          </span>
        </div>
      </div>
    </Modal>
  );
}
