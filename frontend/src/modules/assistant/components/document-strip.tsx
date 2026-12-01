import { text } from '../../ask/labels';
import { DOCS } from '../document-labels';
import type { ChatDocuments } from '../hooks/use-chat-documents';

const TONES = {
  ready: 'border-[#9fd89f] bg-[#f3faf3] text-[#0e700e]',
  working: 'border-[#c7e0f4] bg-[#eff6fc] text-[#004578]',
  failed: 'border-[#f1bbbc] bg-[#fde7e9] text-[#a4262c]',
};

function Bar({ percent }: { percent: number }) {
  return (
    <div className="mt-1 h-1.5 w-full overflow-hidden rounded-full bg-[#dbe9f5]" role="progressbar" aria-valuenow={percent} aria-valuemin={0} aria-valuemax={100}>
      <div className="h-full rounded-full bg-[#0078d4] transition-all" style={{ width: `${percent}%` }} />
    </div>
  );
}

const size = (bytes: number) => (bytes >= 1048576 ? `${(bytes / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`);

/** The documents of this chat above the message box: upload progress, processing status, errors, and the switch that limits answers to them. */
export function DocumentStrip({ docs }: { docs: ChatDocuments }) {
  if (docs.documents.length === 0 && docs.local.length === 0) return null;
  return (
    <div className="mx-auto mb-2 w-full max-w-3xl" aria-label="Uploaded documents">
      <ul className="flex flex-wrap gap-2">
        {docs.local.map((u) => (
          <li key={u.key} className={`min-w-[200px] max-w-[300px] rounded-lg border px-3 py-1.5 text-xs ${u.error ? TONES.failed : TONES.working}`}>
            <div className="flex items-center justify-between gap-2">
              <span className="truncate font-semibold">📄 {u.name}</span>
              {u.error && <button type="button" onClick={() => docs.dismiss(u.key)} className="shrink-0 underline">{text(DOCS.remove)}</button>}
            </div>
            {u.error ? <p role="alert" className="mt-0.5 break-words">{u.error}</p> : (
              <>
                <p className="mt-0.5">{u.percent >= 100 ? text(DOCS.reading) : `${text(DOCS.uploading)} ${u.percent}%`}</p>
                <Bar percent={u.percent} />
              </>
            )}
          </li>
        ))}
        {docs.documents.map((d) => (
          <li key={d.id} className={`min-w-[200px] max-w-[300px] rounded-lg border px-3 py-1.5 text-xs ${d.status === 'ready' ? TONES.ready : d.status === 'failed' ? TONES.failed : TONES.working}`}>
            <p className="truncate font-semibold" title={d.file_name}>📄 {d.file_name}</p>
            <p className="mt-0.5" role="status">
              {d.status === 'ready' ? `✓ ${text(DOCS.ready)}` : `${d.status === 'failed' ? '✕' : '…'} ${d.stage}`}
              <span className="text-[#605e5c]"> · {size(d.size_bytes)}{d.questions > 0 ? ` · ${d.questions} ${text(DOCS.asked)}` : ''}</span>
            </p>
            {d.message && <p className="mt-0.5 break-words">{d.message}</p>}
            {(d.status === 'processing' || d.status === 'waiting') && <Bar percent={d.progress} />}
          </li>
        ))}
      </ul>
      {docs.readyCount > 0 && (
        <label className="mt-1.5 flex cursor-pointer items-center gap-2 text-xs text-[#323130]">
          <input type="checkbox" checked={docs.limit} onChange={(event) => docs.setLimit(event.target.checked)} />
          {text(docs.limit ? DOCS.limit : DOCS.limitOff)}
        </label>
      )}
    </div>
  );
}
