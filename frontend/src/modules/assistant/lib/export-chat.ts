import type { AskTurn } from '../hooks/use-conversation';
import type { ChatMessage, ExportTurn } from '../types';
import { buildVoiceTurns } from './voice-turns';

/** The whole conversation as plain text, oldest first: the same turns the written chat shows. Empty when there is nothing to share. */
export function buildTranscript(title: string, askTurns: AskTurn[], messages: ChatMessage[]): string {
  const turns = buildVoiceTurns(askTurns, messages, '').filter((t) => !t.pending && t.text.trim() !== '');
  if (turns.length === 0) return '';
  const lines = turns.map((t) => `${t.role === 'user' ? 'You' : 'Lawyer AI'}: ${t.text.trim()}`);
  return `${title}\n\n${lines.join('\n\n')}`;
}

/** Long chats do not fit in a share link; past this size the app is opened and the text is copied instead. */
export const MAX_LINK_CHARS = 3500;

export type ShareTarget = 'whatsapp' | 'telegram' | 'email' | 'instagram';

/** Share link for each app, or null when the app has no text-share link (Instagram) or the text is too long for one. */
export function shareLink(target: ShareTarget, title: string, body: string): string | null {
  if (body.length > MAX_LINK_CHARS) return null;
  const q = encodeURIComponent(body);
  switch (target) {
    case 'whatsapp': return `https://wa.me/?text=${q}`;
    case 'telegram': return `https://t.me/share/url?url=${encodeURIComponent(' ')}&text=${q}`;
    case 'email': return `mailto:?subject=${encodeURIComponent(title)}&body=${q}`;
    case 'instagram': return null;
  }
}

/** Where to open the app when the text has to be pasted. */
export const APP_HOME: Record<ShareTarget, string> = {
  whatsapp: 'https://web.whatsapp.com/',
  telegram: 'https://web.telegram.org/',
  email: 'mailto:',
  instagram: 'https://www.instagram.com/direct/inbox/',
};

export function downloadText(filename: string, body: string): void {
  const url = URL.createObjectURL(new Blob([body], { type: 'text/plain;charset=utf-8' }));
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

/** The conversation in the shape the export service takes: speaker, text, time and where the answer came from. */
export function buildExportTurns(askTurns: AskTurn[], messages: ChatMessage[]): ExportTurn[] {
  return buildVoiceTurns(askTurns, messages, '')
    .filter((t) => !t.pending && !t.failed && t.text.trim() !== '')
    .map((t): ExportTurn => ({ role: t.role === 'user' ? 'user' : 'assistant', text: t.text, at: t.at, source: t.source }));
}
