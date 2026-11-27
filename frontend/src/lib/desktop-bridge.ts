/** The bridge the Windows desktop app (Electron) puts on the page. Absent in a normal browser, so every use checks for it. */
export interface DesktopEntry {
  name: string;
  path: string;
  isDir: boolean;
  size: number;
  modified: string;
}

export interface DesktopFile {
  name: string;
  path: string;
  folder: string;
  size: number;
  modified: string;
}

/** A file the search of this computer returned. */
export interface FoundFile {
  path: string;
  name: string;
  folder: string;
  size: number;
  modified: string;
}

export type FoundPreview =
  | { kind: 'pdf' | 'image'; mime: string; data: Uint8Array }
  | { kind: 'text'; text: string }
  | { kind: 'none'; reason: string };

export interface DesktopBridge {
  isDesktop: true;
  folders: () => Promise<string[]>;
  pickFolder: () => Promise<string | null>;
  removeFolder: (dir: string) => Promise<string[]>;
  listFolder: (dir: string) => Promise<DesktopEntry[]>;
  searchFiles: (query: string) => Promise<DesktopFile[]>;
  fileCandidates: (query: string) => Promise<DesktopFile[]>;
  readFile: (path: string) => Promise<{ name: string; mime: string; data: Uint8Array }>;
  /** One of the AI's file tools (list_files, read_file, write_file, edit_file) inside the chosen project folder. */
  projectTool: (root: string, tool: string, args: Record<string, unknown>, onlyFile?: string) => Promise<{ ok: boolean; text: string }>;
  /** Searches the whole computer for a file by name (the page asks the user first). */
  findFiles: (query: string) => Promise<{ files: FoundFile[]; searched: number; stopped: boolean }>;
  previewFound: (file: string) => Promise<FoundPreview>;
  /** The user says this is THE file: only now may the AI work on it. Returns its real path. */
  confirmFound: (file: string) => Promise<string>;
  revealFound: (file: string) => Promise<void>;
  openFound: (file: string) => Promise<string>;
}

export function desktopBridge(): DesktopBridge | null {
  const bridge = (window as unknown as { lawyerDesktop?: DesktopBridge }).lawyerDesktop;
  return bridge?.isDesktop ? bridge : null;
}

/** A file chosen on this PC as a browser File, so it takes the same route as a file picked with the paperclip. */
export async function readDesktopFile(bridge: DesktopBridge, path: string): Promise<File> {
  const read = await bridge.readFile(path);
  return new File([read.data as BlobPart],read.name, { type: read.mime });
}
