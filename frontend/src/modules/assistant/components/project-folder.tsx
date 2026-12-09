import { useEffect, useState } from 'react';
import { errorMessage } from '../../../lib/api-client';
import type { DesktopBridge } from '../../../lib/desktop-bridge';
import { fileName, setFocusFile, useFocusFile } from '../../../lib/focus-file';
import { setProjectFolder, useProjectFolder } from '../../../lib/project-folder';

const folderName = (path: string) => path.split(/[\\/]/).filter(Boolean).pop() || path;

/** "Project or folder" under the message box (desktop app only): pick the folder Lawyer AI works in, or clear it. */
export function ProjectFolder({ bridge, disabled }: { bridge: DesktopBridge; disabled?: boolean }) {
  const folder = useProjectFolder();
  const file = useFocusFile();
  const [error, setError] = useState<string | null>(null);

  // A remembered folder that was removed from the added folders (or deleted from the PC) is forgotten.
  useEffect(() => {
    if (!folder) return;
    void bridge.folders().then((list) => { if (!list.includes(folder)) setProjectFolder(null); }).catch(() => undefined);
  }, [bridge, folder]);

  async function choose() {
    setError(null);
    try {
      const picked = await bridge.pickFolder();
      if (picked) { setProjectFolder(picked); setFocusFile(null); }
    } catch (caught) {
      setError(errorMessage(caught));
    }
  }

  return (
    <div className="flex min-w-0 items-center gap-1.5 text-xs">
      <button type="button" disabled={disabled} onClick={() => void choose()} title={folder ?? 'Choose the folder Lawyer AI should work in'}
        className="flex min-h-7 min-w-0 max-w-[260px] items-center gap-1.5 rounded-full border border-[#c8c6c4] px-2.5 text-[#201f1e] hover:bg-[#f3f2f1] disabled:opacity-40">
        <span aria-hidden>📁</span>
        <span className="truncate">{folder ? folderName(folder) : 'Project or folder'}</span>
      </button>
      {folder && (
        <button type="button" disabled={disabled} onClick={() => setProjectFolder(null)} aria-label="Stop using this folder" title="Stop using this folder"
          className="flex h-6 w-6 items-center justify-center rounded-full text-[#605e5c] hover:bg-[#f3f2f1] disabled:opacity-40">×</button>
      )}
      {file && (
        <span className="flex min-w-0 items-center gap-1 rounded-full border border-[#0078d4] bg-[#eff6fc] px-2.5 text-[#0f548c]" title={file}>
          <span aria-hidden>📄</span>
          <span className="max-w-[220px] truncate">{fileName(file)}</span>
          <button type="button" disabled={disabled} onClick={() => setFocusFile(null)} aria-label="Stop working on this file" title="Stop working on this file"
            className="flex h-6 w-6 items-center justify-center rounded-full hover:bg-[#deecf9] disabled:opacity-40">×</button>
        </span>
      )}
      {error && <span className="text-[#d13438]" role="alert">{error}</span>}
    </div>
  );
}
