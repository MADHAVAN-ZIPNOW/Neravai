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

export interface DesktopBridge {
  isDesktop: true;
  folders: () => Promise<string[]>;
  pickFolder: () => Promise<string | null>;
  removeFolder: (dir: string) => Promise<string[]>;
  listFolder: (dir: string) => Promise<DesktopEntry[]>;
  searchFiles: (query: string) => Promise<DesktopFile[]>;
  fileCandidates: (query: string) => Promise<DesktopFile[]>;
  readFile: (path: string) => Promise<{ name: string; mime: string; data: Uint8Array }>;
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
