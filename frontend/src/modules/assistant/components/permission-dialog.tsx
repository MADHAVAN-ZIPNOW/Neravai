import { useEffect, useRef } from 'react';
import type { Decision, PermissionRequest } from '../hooks/use-project-agent';

const text = (value: unknown, limit: number) => {
  const s = typeof value === 'string' ? value : '';
  return s.length > limit ? `${s.slice(0, limit)}…` : s;
};

function Preview({ label, body, tone }: { label: string; body: string; tone: 'old' | 'new' | 'plain' }) {
  const colors = tone === 'old' ? 'border-[#f1bbbc] bg-[#fdf3f4]' : tone === 'new' ? 'border-[#9fd89f] bg-[#f1faf1]' : 'border-[#e1dfdd] bg-[#faf9f8]';
  return (
    <div>
      <p className="mb-1 text-xs font-semibold text-[#605e5c]">{label}</p>
      <pre className={`max-h-32 overflow-hidden whitespace-pre-wrap break-words rounded border px-3 py-2 text-xs text-[#201f1e] ${colors}`}>{body || '(empty)'}</pre>
    </div>
  );
}

function Buttons({ onDecide, deny }: { onDecide: (decision: Decision) => void; deny: React.RefObject<HTMLButtonElement> }) {
  return (
    <div className="mt-5 flex flex-wrap justify-end gap-2">
      <button ref={deny} type="button" onClick={() => onDecide('deny')}
        className="min-h-10 rounded border border-[#d1d1d1] bg-white px-4 text-sm font-semibold text-[#242424] hover:bg-[#f5f5f5]">Deny</button>
      <button type="button" onClick={() => onDecide('always')}
        className="min-h-10 rounded border border-[#0078d4] bg-white px-4 text-sm font-semibold text-[#0078d4] hover:bg-[#eff6fc]" title="Until you close the app or change the folder">Always allow</button>
      <button type="button" onClick={() => onDecide('once')}
        className="min-h-10 rounded bg-[#0078d4] px-4 text-sm font-semibold text-white hover:bg-[#106ebe]">Allow once</button>
    </div>
  );
}

/** Before the AI uses the web: exactly which words (search) or which address (page) would leave this computer. */
function WebDialog({ request, onDecide, deny }: { request: PermissionRequest; onDecide: (decision: Decision) => void; deny: React.RefObject<HTMLButtonElement> }) {
  const fetching = request.args.kind === 'fetch';
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4 backdrop-blur-[1px]">
      <div role="dialog" aria-modal="true" aria-labelledby="permission-title" className="w-full max-w-lg rounded-xl border border-[#e1dfdd] bg-white p-6 shadow-xl">
        <h2 id="permission-title" className="text-lg font-semibold text-[#242424]">{fetching ? 'Allow Lawyer AI to open this web page?' : 'Allow Lawyer AI to search the web?'}</h2>
        <div className="mt-3"><Preview label={fetching ? 'Address' : 'Search for'} body={text(fetching ? request.args.url : request.args.query, 600)} tone="plain" /></div>
        <p className="mt-3 text-xs text-[#605e5c]">Only this text is sent out. Check that it has no client or party names.</p>
        <Buttons onDecide={onDecide} deny={deny} />
      </div>
    </div>
  );
}

/** Before the AI searches the whole computer for a file by name. */
function SearchDialog({ request, onDecide, deny }: { request: PermissionRequest; onDecide: (decision: Decision) => void; deny: React.RefObject<HTMLButtonElement> }) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4 backdrop-blur-[1px]">
      <div role="dialog" aria-modal="true" aria-labelledby="permission-title" className="w-full max-w-lg rounded-xl border border-[#e1dfdd] bg-white p-6 shadow-xl">
        <h2 id="permission-title" className="text-lg font-semibold text-[#242424]">Allow Lawyer AI to search this computer for a file?</h2>
        <div className="mt-3"><Preview label="Looking for" body={text(request.args.query, 300)} tone="plain" /></div>
        <p className="mt-3 text-xs text-[#605e5c]">It looks at file names in Downloads, Desktop, Documents and your drives (not Windows or program folders). Nothing is opened until you pick and confirm a file.</p>
        <Buttons onDecide={onDecide} deny={deny} />
      </div>
    </div>
  );
}

/** Asks before the AI changes a file on this PC: what it wants to do, then Allow once / Always allow / Deny. Escape denies. */
export function PermissionDialog({ request, onDecide }: { request: PermissionRequest; onDecide: (decision: Decision) => void }) {
  const deny = useRef<HTMLButtonElement>(null);
  const onDecideRef = useRef(onDecide);
  onDecideRef.current = onDecide;
  useEffect(() => {
    deny.current?.focus();
    const onKeyDown = (event: KeyboardEvent) => { if (event.key === 'Escape') onDecideRef.current('deny'); };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  if (request.tool === 'web_access') return <WebDialog request={request} onDecide={onDecide} deny={deny} />;
  if (request.tool === 'find_on_computer') return <SearchDialog request={request} onDecide={onDecide} deny={deny} />;
  const path = text(request.args.path, 200) || '(no name)';
  const editing = request.tool === 'edit_file' || request.tool === 'edit_docx';
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4 backdrop-blur-[1px]">
      <div role="dialog" aria-modal="true" aria-labelledby="permission-title" className="w-full max-w-lg rounded-xl border border-[#e1dfdd] bg-white p-6 shadow-xl">
        <h2 id="permission-title" className="text-lg font-semibold text-[#242424]">{editing ? 'Allow Lawyer AI to edit this file?' : 'Allow Lawyer AI to write this file?'}</h2>
        <p className="mt-1 break-all text-sm text-[#424242]"><span aria-hidden>📄 </span>{path}</p>
        <div className="mt-3 space-y-3">
          {editing ? (
            <>
              <Preview label="Replace this" body={text(request.args.old_string, 600)} tone="old" />
              <Preview label="With this" body={text(request.args.new_string, 600)} tone="new" />
            </>
          ) : (
            <Preview label={request.tool === 'create_docx' ? 'A new Word file with this text' : 'The file will contain (it is created, or replaced if it exists)'}
              body={text(request.args.content, 900)} tone="plain" />
          )}
        </div>
        <p className="mt-3 text-xs text-[#605e5c]">The old version of the file is saved as a backup before it changes.</p>
        <div className="mt-5 flex flex-wrap justify-end gap-2">
          <button ref={deny} type="button" onClick={() => onDecide('deny')}
            className="min-h-10 rounded border border-[#d1d1d1] bg-white px-4 text-sm font-semibold text-[#242424] hover:bg-[#f5f5f5]">Deny</button>
          <button type="button" onClick={() => onDecide('always')}
            className="min-h-10 rounded border border-[#0078d4] bg-white px-4 text-sm font-semibold text-[#0078d4] hover:bg-[#eff6fc]" title="Until you close the app or change the folder">Always allow</button>
          <button type="button" onClick={() => onDecide('once')}
            className="min-h-10 rounded bg-[#0078d4] px-4 text-sm font-semibold text-white hover:bg-[#106ebe]">Allow once</button>
        </div>
      </div>
    </div>
  );
}
