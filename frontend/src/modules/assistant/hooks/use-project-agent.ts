import { useCallback, useEffect, useRef, useState } from 'react';
import type { DesktopBridge, FoundFile } from '../../../lib/desktop-bridge';
import { fileName, folderOf, setFocusFile } from '../../../lib/focus-file';
import { sendToolResult, streamProjectAgent, type AgentEvent } from '../services/project-agent-api';

export type Decision = 'once' | 'always' | 'deny';
export interface PermissionRequest { tool: string; args: Record<string, unknown> }
export interface FindRequest { query: string; files: FoundFile[] }
/** What the AI may work on: a folder the user added, or ONE file the user confirmed after a search (then `root` is its folder). */
export interface Scope { root: string | null; only: string | null }

const CHANGES = new Set(['write_file', 'edit_file', 'edit_docx', 'create_docx']);
const label = (value: unknown) => (typeof value === 'string' && value ? (value.length > 80 ? `${value.slice(0, 80)}…` : value) : 'the web');
const arg = (args: Record<string, unknown>) => (typeof args.path === 'string' && args.path ? args.path : 'the project folder');
const NO_SCOPE = 'No folder or file is open yet. Use find_on_computer to find the file, or ask the user to choose a folder.';

/** One line for the chat: what the AI is doing or did. */
export function describe(tool: string, args: Record<string, unknown>, ok?: boolean): string {
  if (tool === 'find_on_computer') return ok === false ? 'Could not search this computer' : `Searched this computer for "${label(args.query)}"`;
  if (tool === 'search_files') return ok === false ? 'Could not search the files' : `Searched the files for "${label(args.query)}"`;
  if (tool === 'web_access') return args.kind === 'fetch' ? `Opened ${label(args.url)}` : `Searched the web for "${label(args.query)}"`;
  const target = arg(args);
  if (ok === false) return `Could not ${tool === 'list_files' ? 'look in' : tool === 'read_file' || tool === 'read_bytes' ? 'read' : 'change'} ${target}`;
  switch (tool) {
    case 'list_files': return `Looked in ${target}`;
    case 'read_file':
    case 'read_bytes': return `Read ${target}`;
    case 'write_file':
    case 'create_docx': return `Wrote ${target}`;
    case 'edit_file':
    case 'edit_docx': return `Edited ${target}`;
    default: return tool;
  }
}

type ToolRequest = Extract<AgentEvent, { type: 'tool_request' }>;

/**
 * Runs one message through Claude working on the chosen folder or file. Looking (list/read) happens by itself inside that scope. These
 * first ask the user (allow once, always allow until the app is reloaded or the scope changes, or deny): changing a file, using the web,
 * and searching the whole computer. A file found on the computer is shown to the user, who must confirm it before anything is read or changed.
 */
export function useProjectAgent(bridge: DesktopBridge | null) {
  const [waiting, setWaiting] = useState<PermissionRequest | null>(null);
  const [finding, setFinding] = useState<FindRequest | null>(null);
  const resolver = useRef<((decision: Decision) => void) | null>(null);
  const chooser = useRef<((path: string | null) => void) | null>(null);
  const always = useRef(new Set<string>());
  const scopeKey = useRef<string | null>(null);
  const abort = useRef<AbortController | null>(null);

  useEffect(() => () => abort.current?.abort(), []);

  const decide = useCallback((decision: Decision) => {
    resolver.current?.(decision);
    resolver.current = null;
    setWaiting(null);
  }, []);

  const choose = useCallback((path: string | null) => {
    chooser.current?.(path);
    chooser.current = null;
    setFinding(null);
  }, []);

  const ask = useCallback((request: PermissionRequest) => new Promise<Decision>((resolve) => { resolver.current = resolve; setWaiting(request); }), []);
  const pick = useCallback((request: FindRequest) => new Promise<string | null>((resolve) => { chooser.current = resolve; setFinding(request); }), []);

  const run = useCallback(async (start: Scope, name: string, message: string, history: { role: 'user' | 'assistant'; content: string }[], model: string,
    onActivity: (line: string) => void, onStatus?: (text: string) => void): Promise<string> => {
    if (!bridge) throw new Error('The project folder needs the Lawyer AI desktop app.');
    const scope: Scope = { ...start };
    const key = start.only ?? start.root;
    if (scopeKey.current !== key) { always.current.clear(); scopeKey.current = key; }
    const controller = new AbortController();
    abort.current = controller;
    let runId = '';
    const outcome: { reply: string | null; failure: string | null } = { reply: null, failure: null };

    /** The question to the user for tools that need one: true when allowed. */
    async function allowedBy(group: string, event: ToolRequest): Promise<boolean> {
      if (always.current.has(group)) return true;
      const decision = controller.signal.aborted ? 'deny' : await ask({ tool: event.tool, args: event.args });
      if (decision === 'always') always.current.add(group);
      return decision !== 'deny';
    }

    async function findOnComputer(event: ToolRequest): Promise<{ ok: boolean; text: string; line: string }> {
      const query = typeof event.args.query === 'string' ? event.args.query : '';
      if (!(await allowedBy('pcsearch', event))) {
        return { ok: false, text: 'The user did not allow searching this computer, so it was not done.', line: 'You did not allow: searching this computer' };
      }
      onStatus?.('Searching this computer…');
      try {
        const result = await bridge!.findFiles(query);
        if (!result.files.length) {
          const limit = result.stopped ? ', the search stopped at its time limit' : '';
          return { ok: true, line: describe(event.tool, event.args),
            text: `No file with that name was found on this computer (${result.searched} items checked${limit}). Ask the user for another name or part of it.` };
        }
        const chosen = await pick({ query, files: result.files });
        if (!chosen) return { ok: true, line: describe(event.tool, event.args), text: 'The user said none of these files is the one. Ask for more details of the name, or where it might be.' };
        const real = await bridge!.confirmFound(chosen);
        scope.root = folderOf(real);
        scope.only = real;
        setFocusFile(real);
        return { ok: true, line: `Found ${fileName(real)}`,
          text: `The user confirmed this file: ${real}\nIt is now open. Use read_file or edit_file with the path "${fileName(real)}". Tell the user where it is (the full path above).` };
      } catch (error) {
        return { ok: false, line: describe(event.tool, event.args, false), text: error instanceof Error ? error.message : 'The search failed.' };
      }
    }

    async function otherTool(event: ToolRequest): Promise<{ ok: boolean; text: string; line: string }> {
      const group = event.tool === 'web_access' ? 'web' : CHANGES.has(event.tool) ? 'changes' : null;
      const allowed = group ? await allowedBy(group, event) : true;
      if (!allowed) {
        const text = event.tool === 'web_access' ? 'The user did not allow web access for this, so it was not done.' : 'The user did not allow this change, so nothing was done.';
        return { ok: false, text, line: `You did not allow: ${describe(event.tool, event.args).toLowerCase()}` };
      }
      if (event.tool === 'web_access') return { ok: true, text: 'The user allowed it.', line: describe(event.tool, event.args) };  // only a question
      if (!scope.root) return { ok: false, text: NO_SCOPE, line: describe(event.tool, event.args, false) };
      const result = await bridge!.projectTool(scope.root, event.tool, event.args, scope.only ?? undefined);
      return { ...result, line: describe(event.tool, event.args, result.ok) };
    }

    async function handle(event: AgentEvent) {
      if (event.type === 'start') { runId = event.run; return; }
      if (event.type === 'progress') { onStatus?.(event.text); return; }
      if (event.type === 'done') { outcome.reply = event.reply; return; }
      if (event.type === 'error') { outcome.failure = event.message; return; }
      if (event.type !== 'tool_request') return;
      const { ok, text, line } = event.tool === 'find_on_computer' ? await findOnComputer(event) : await otherTool(event);
      onActivity(line);
      try { await sendToolResult(runId, event.id, ok, text); } catch { /* the request ended meanwhile; the stream reports the outcome */ }
    }

    try {
      await streamProjectAgent({ message, folder: name, history, model }, handle, controller.signal);
    } finally {
      decide('deny');
      choose(null);
    }
    if (outcome.failure !== null) throw new Error(outcome.failure);
    return outcome.reply ?? 'Done.';
  }, [bridge, ask, pick, decide, choose]);

  return { run, permission: waiting, decide, finding, choose };
}
