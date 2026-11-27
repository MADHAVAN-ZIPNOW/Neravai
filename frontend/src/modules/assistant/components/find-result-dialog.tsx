import { useEffect, useState } from 'react';
import type { DesktopBridge, FoundFile, FoundPreview } from '../../../lib/desktop-bridge';
import { Modal } from '../../../ui/modal';

const size = (bytes: number) => (bytes >= 1048576 ? `${(bytes / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`);

/** The file itself, as far as it can be shown: a PDF or picture from a temporary blob URL, or the start of its text. */
function Preview({ bridge, file }: { bridge: DesktopBridge; file: FoundFile }) {
  const [shown, setShown] = useState<{ url: string; kind: 'pdf' | 'image' } | { text: string } | { note: string } | null>(null);

  useEffect(() => {
    let cancelled = false;
    let objectUrl: string | null = null;
    setShown(null);
    bridge.previewFound(file.path).then((preview: FoundPreview) => {
      if (cancelled) return;
      if (preview.kind === 'pdf' || preview.kind === 'image') {
        objectUrl = URL.createObjectURL(new Blob([preview.data as BlobPart], { type: preview.mime }));
        setShown({ url: objectUrl, kind: preview.kind });
      } else if (preview.kind === 'text') {
        setShown({ text: preview.text || '(no text in this file)' });
      } else if (preview.kind === 'none') {
        setShown({ note: preview.reason });
      }
    }).catch(() => { if (!cancelled) setShown({ note: 'The preview could not be shown. Use Open to look at the file.' }); });
    return () => { cancelled = true; if (objectUrl) URL.revokeObjectURL(objectUrl); };
  }, [bridge, file.path]);

  if (!shown) return <p className="p-4 text-sm text-[#605e5c]" role="status">Loading the file…</p>;
  if ('url' in shown) {
    return shown.kind === 'pdf'
      ? <iframe title={`Preview of ${file.name}`} src={shown.url} className="h-full w-full rounded border border-[#e1dfdd]" />
      : <img src={shown.url} alt={`Preview of ${file.name}`} className="max-h-full max-w-full rounded border border-[#e1dfdd] object-contain" />;
  }
  if ('text' in shown) return <pre className="h-full overflow-hidden whitespace-pre-wrap break-words rounded border border-[#e1dfdd] bg-[#faf9f8] p-3 text-xs text-[#201f1e]">{shown.text}</pre>;
  return <p className="p-4 text-sm text-[#605e5c]">{shown.note}</p>;
}

interface Props {
  bridge: DesktopBridge;
  query: string;
  files: FoundFile[];
  /** The chosen file's path, or null for "none of these". */
  onChoose: (path: string | null) => void;
}

/**
 * Shows the files the search found, each with where it is and a look at its contents, so the user can say which one is THE file.
 * Nothing is read or changed by the AI until "This is the file" is pressed.
 */
export function FindResultDialog({ bridge, query, files, onChoose }: Props) {
  const [selected, setSelected] = useState(files[0]?.path ?? '');
  const file = files.find((f) => f.path === selected) ?? files[0];

  return (
    <Modal title={`Found on this computer: ${query}`} onClose={() => onChoose(null)}>
      <div className="flex h-full min-h-0 flex-col gap-3 p-4 text-sm">
        <p className="text-[#424242]">{files.length === 1 ? 'I found this file.' : `I found ${files.length} files that fit.`} Check the file, then confirm it. I will not open or change anything until you do.</p>
        <div className="flex min-h-0 flex-1 gap-3">
          <ul className="w-2/5 shrink-0 divide-y divide-[#edebe9] overflow-y-auto rounded border border-[#e1dfdd]" aria-label="Files found">
            {files.map((f) => (
              <li key={f.path}>
                <button type="button" onClick={() => setSelected(f.path)} aria-pressed={f.path === selected}
                  className={`block w-full px-3 py-2 text-left hover:bg-[#f3f2f1] ${f.path === selected ? 'bg-[#eff6fc]' : ''}`}>
                  <span className="block truncate font-medium text-[#201f1e]">{f.name}</span>
                  <span className="block break-all text-xs text-[#605e5c]">{f.folder}</span>
                  <span className="block text-xs text-[#8a8886]">{f.modified.slice(0, 10)} · {size(f.size)}</span>
                </button>
              </li>
            ))}
          </ul>
          <div className="flex min-w-0 flex-1 items-center justify-center overflow-hidden">{file && <Preview bridge={bridge} file={file} />}</div>
        </div>
        {file && <p className="break-all text-xs text-[#605e5c]"><span className="font-semibold">Location: </span>{file.path}</p>}
        <div className="flex flex-wrap items-center justify-end gap-2">
          {file && (
            <>
              <button type="button" onClick={() => void bridge.revealFound(file.path)}
                className="min-h-9 rounded border border-[#c8c6c4] px-3 hover:bg-[#f3f2f1]">Show in folder</button>
              <button type="button" onClick={() => void bridge.openFound(file.path)}
                className="min-h-9 rounded border border-[#c8c6c4] px-3 hover:bg-[#f3f2f1]">Open</button>
            </>
          )}
          <button type="button" onClick={() => onChoose(null)} className="min-h-9 rounded border border-[#c8c6c4] px-4 font-semibold hover:bg-[#f3f2f1]">None of these</button>
          <button type="button" disabled={!file} onClick={() => file && onChoose(file.path)}
            className="min-h-9 rounded bg-[#0078d4] px-4 font-semibold text-white hover:bg-[#106ebe] disabled:opacity-40">This is the file</button>
        </div>
      </div>
    </Modal>
  );
}
