import { createContext, useContext, useMemo, useState, type ReactNode } from 'react';
import { apiBlob, errorMessage } from '../../../lib/api-client';
import { text } from '../../ask/labels';
import { ARTIFACT } from '../chat-labels';
import {
  downloadName, isPicture, MAX_PREVIEW_CHARS, mailtoHref, parseEmail, parseSlides, runsScript, sandboxDocument,
  type ArtifactInfo, type ArtifactKind,
} from '../lib/artifacts';

/** On the public share page a page or tool never runs until the visitor chooses to run it. Everywhere else it previews at once (still sandboxed). */
const SharedView = createContext(false);
export function SharedViewProvider({ children }: { children: ReactNode }) {
  return <SharedView.Provider value>{children}</SharedView.Provider>;
}

const BUTTON = 'rounded border border-[#d1d1d1] bg-white px-2.5 py-1 text-xs font-semibold text-[#242424] hover:bg-[#f5f5f5] disabled:text-[#bdbdbd]';
const PRIMARY = 'rounded bg-[#0f6cbd] px-2.5 py-1 text-xs font-semibold text-white hover:bg-[#115ea3]';

function save(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = name; // a download only: the blob address is never opened, because it would run with this app's origin
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

async function copyText(value: string) {
  try {
    await navigator.clipboard.writeText(value);
  } catch {
    const area = document.createElement('textarea');
    area.value = value;
    area.style.position = 'fixed';
    area.style.opacity = '0';
    document.body.appendChild(area);
    area.select();
    document.execCommand('copy');
    area.remove();
  }
}

function SlideViewer({ body }: { body: string }) {
  const slides = useMemo(() => parseSlides(body), [body]);
  const [index, setIndex] = useState(0);
  const slide = slides[Math.min(index, slides.length - 1)];
  if (!slide) return <p className="px-4 py-3 text-sm text-[#605e5c]">{text(ARTIFACT.noPreview)}</p>;
  const first = index === 0;
  return (
    <div className="px-4 py-3">
      <div className="relative aspect-video w-full overflow-hidden rounded-lg border border-[#e1dfdd] bg-white">
        <div className="absolute inset-y-0 left-0 w-2 bg-[#0f6cbd]" />
        <div className={`flex h-full flex-col overflow-auto py-5 pl-8 pr-6 ${first ? 'justify-center' : ''}`}>
          <p className={`font-semibold text-[#0f6cbd] ${first ? 'text-2xl' : 'text-lg'}`}>{slide.title || text(ARTIFACT.untitled)}</p>
          <ul className="mt-3 space-y-1.5 text-sm text-[#201f1e]">
            {slide.lines.map((line, i) => (
              <li key={i} className={line.bullet ? 'list-disc' : first ? 'text-[#605e5c]' : ''} style={{ marginLeft: line.bullet ? 18 + line.level * 18 : 0 }}>{line.text}</li>
            ))}
          </ul>
        </div>
      </div>
      <div className="mt-2 flex items-center justify-center gap-3 text-xs text-[#605e5c]">
        <button type="button" className={BUTTON} disabled={index === 0} onClick={() => setIndex(index - 1)} aria-label={text(ARTIFACT.prev)}>‹</button>
        <span>{text(ARTIFACT.slide)} {index + 1} {text(ARTIFACT.of)} {slides.length}</span>
        <button type="button" className={BUTTON} disabled={index >= slides.length - 1} onClick={() => setIndex(index + 1)} aria-label={text(ARTIFACT.next)}>›</button>
      </div>
    </div>
  );
}

function Frame({ kind, body }: { kind: ArtifactKind; body: string }) {
  const doc = useMemo(() => sandboxDocument(kind, body), [kind, body]);
  if (doc === null) return <p className="px-4 py-3 text-sm text-[#605e5c]">{text(ARTIFACT.noPreview)}</p>;
  return (
    // no allow-same-origin: the page gets an opaque origin, so it cannot read this app's storage, login or API. Pictures get no script at all.
    <iframe title="artifact preview" sandbox={runsScript(kind) ? 'allow-scripts' : ''} srcDoc={doc} referrerPolicy="no-referrer" allow="" loading="lazy"
      className="block h-[26rem] w-full resize-y border-0 bg-white" />
  );
}

/**
 * One thing Claude made: a Preview (a sandboxed page or picture, slides, a document, an email) and the code, with Copy, Download and Edit. Edits stay in this
 * view (nothing is saved back); asking Claude for a change in the chat makes a new version, saved in the conversation like any reply.
 */
export function ArtifactCard({ info, source, closed, renderText }: { info: ArtifactInfo; source: string; closed: boolean; renderText: (value: string) => ReactNode }) {
  const shared = useContext(SharedView);
  const { kind } = info;
  const label = ARTIFACT[kind];
  const previewable = kind !== 'code';
  const [tab, setTab] = useState<'preview' | 'code'>(previewable ? 'preview' : 'code');
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(source);
  const [body, setBody] = useState(source);
  const [running, setRunning] = useState(!(shared && runsScript(kind)));
  const [done, setDone] = useState('');
  const [problem, setProblem] = useState('');
  const email = kind === 'email' ? parseEmail(body) : null;
  const mailto = email ? mailtoHref(email.subject, email.message) : null;
  const tooLarge = body.length > MAX_PREVIEW_CHARS;

  const flash = (what: string) => {
    setDone(what);
    window.setTimeout(() => setDone(''), 1500);
  };
  const file = async (extension: 'pptx' | 'docx') => {
    setProblem('');
    try {
      const blob = await apiBlob('/api/chat/export', { method: 'POST', body: JSON.stringify({ kind: extension, title: info.title, content: body }) });
      save(blob, downloadName(info, extension));
    } catch (error) {
      setProblem(`${text(ARTIFACT.fileFailed)} ${errorMessage(error)}`);
    }
  };
  const plainFile = (extension?: string) => save(new Blob([body], { type: 'text/plain;charset=utf-8' }), downloadName(info, extension));

  const preview = () => {
    if (tooLarge) return <p className="px-4 py-3 text-sm text-[#605e5c]">{text(ARTIFACT.tooLarge)}</p>;
    if (kind === 'slides') return <SlideViewer body={body} />;
    if (kind === 'document') return <div className="px-4 py-3">{renderText(body)}</div>;
    if (email) {
      return (
        <div className="space-y-2 px-4 py-3 text-sm text-[#201f1e]">
          <p><span className="font-semibold text-[#605e5c]">{text(ARTIFACT.subject)}: </span>{email.subject}</p>
          <p className="whitespace-pre-wrap break-words rounded-md bg-[#faf9f8] px-3 py-2.5 leading-6">{email.message}</p>
          <p className="text-xs text-[#835b00]">{text(ARTIFACT.draftOnly)}</p>
        </div>
      );
    }
    if (runsScript(kind) && !running) {
      return (
        <div className="space-y-2 px-4 py-4">
          <p className="text-xs text-[#605e5c]">{text(ARTIFACT.sharedRun)}</p>
          <button type="button" className={PRIMARY} onClick={() => setRunning(true)}>{text(ARTIFACT.run)}</button>
        </div>
      );
    }
    return <Frame kind={kind} body={body} />;
  };

  return (
    <div className="my-1 overflow-hidden rounded-xl border border-[#e1dfdd] bg-white shadow-[0_1px_2px_rgba(0,0,0,0.06)]">
      <div className="flex flex-wrap items-center gap-2 border-b border-[#f3f2f1] bg-[#faf9f8] px-3 py-2">
        <span className="rounded-full bg-[#eff6fc] px-2 py-0.5 text-[11px] font-semibold text-[#004578]">{text(label)}</span>
        <span className="min-w-0 flex-1 truncate text-sm font-semibold text-[#201f1e]">{info.title || (info.lang ? info.lang : text(label))}</span>
        {previewable && (
          <div role="tablist" className="flex overflow-hidden rounded border border-[#d1d1d1]">
            {(['preview', 'code'] as const).map((id) => (
              <button key={id} type="button" role="tab" aria-selected={tab === id} onClick={() => setTab(id)}
                className={`px-2.5 py-1 text-xs font-semibold ${tab === id ? 'bg-[#0f6cbd] text-white' : 'bg-white text-[#242424] hover:bg-[#f5f5f5]'}`}>
                {text(id === 'preview' ? ARTIFACT.preview : kind === 'slides' || kind === 'document' || kind === 'email' ? ARTIFACT.textTab : ARTIFACT.source)}
              </button>
            ))}
          </div>
        )}
      </div>

      {tab === 'preview' && previewable ? preview() : editing ? (
        <textarea value={draft} onChange={(e) => setDraft(e.target.value)} spellCheck={false} aria-label={text(ARTIFACT.edit)}
          className="block h-80 w-full resize-y border-0 bg-[#fbfbfb] p-3 font-mono text-[12.5px] leading-5 text-[#201f1e] outline-none" />
      ) : (
        <pre className="max-h-96 overflow-auto bg-[#fbfbfb] p-3 text-[12.5px] leading-5 text-[#201f1e]"><code>{body}</code></pre>
      )}

      {!closed && <p className="border-t border-[#ffe8a3] bg-[#fffbeb] px-3 py-1.5 text-xs text-[#835b00]">{text(ARTIFACT.incomplete)}</p>}
      {problem && <p role="alert" className="border-t border-[#f1bbbc] bg-[#fde7e9] px-3 py-1.5 text-xs text-[#a4262c]">{problem}</p>}

      <div className="flex flex-wrap items-center gap-1.5 border-t border-[#f3f2f1] px-3 py-2">
        <button type="button" className={BUTTON} onClick={() => void copyText(email ? `Subject: ${email.subject}\n\n${email.message}` : body).then(() => flash('copy'))}>
          {done === 'copy' ? text(ARTIFACT.copied) : text(ARTIFACT.copy)}
        </button>
        {kind === 'slides' && <button type="button" className={BUTTON} onClick={() => void file('pptx')}>{text(ARTIFACT.downloadPptx)}</button>}
        {kind === 'document' && (
          <>
            <button type="button" className={BUTTON} onClick={() => void file('docx')}>{text(ARTIFACT.downloadDocx)}</button>
            <button type="button" className={BUTTON} onClick={() => plainFile('md')}>{text(ARTIFACT.downloadMd)}</button>
          </>
        )}
        {kind !== 'slides' && kind !== 'document' && kind !== 'email' && <button type="button" className={BUTTON} onClick={() => plainFile()}>{text(ARTIFACT.download)}</button>}
        {mailto && <a className={BUTTON} href={mailto}>{text(ARTIFACT.openEmail)}</a>}
        {!editing ? (
          <button type="button" className={BUTTON} onClick={() => { setDraft(body); setEditing(true); setTab('code'); }}>{text(ARTIFACT.edit)}</button>
        ) : (
          <>
            <button type="button" className={PRIMARY} onClick={() => { setBody(draft); setEditing(false); setRunning(true); if (previewable) setTab('preview'); }}>
              {previewable ? text(ARTIFACT.apply) : text(ARTIFACT.done)}
            </button>
            <button type="button" className={BUTTON} onClick={() => { setDraft(source); setBody(source); setEditing(false); }}>{text(ARTIFACT.reset)}</button>
          </>
        )}
        {(runsScript(kind) || isPicture(kind)) && tab === 'preview' && running && <span className="ml-auto text-[11px] text-[#8a8886]">{text(ARTIFACT.sandbox)}</span>}
      </div>
    </div>
  );
}
