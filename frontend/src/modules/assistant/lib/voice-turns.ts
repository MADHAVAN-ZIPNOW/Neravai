import { text } from '../../ask/labels';
import { LABELS as ASK } from '../../ask/labels';
import type { AskTurn } from '../hooks/use-conversation';
import type { ChatMessage } from '../types';

export type VoiceSource = 'docs' | 'web' | 'model';

/** One line of the voice conversation: what the user said, or what Lawyer AI answered. `pending` = the answer is still being written. */
export interface VoiceTurn {
  id: string;
  role: 'user' | 'ai';
  text: string;
  at: string;
  pending: boolean;
  /** The answer could not be produced: shown, but never read aloud. */
  failed: boolean;
  /** Where the answer came from: the user's documents, the web, or Claude's own knowledge. Null for questions and petition drafting. */
  source: VoiceSource | null;
}

/** Document answers carry [1] [2] source markers for the written chat; spoken-style text reads better without them. */
export function plainAnswer(answer: string): string {
  return answer.replace(/\s*\[\d+\]/g, '').trim();
}

/** A document answer is 'docs'; a free reply is 'web' or 'model' as the server said. An error has no source. */
export function answerSource(turn: AskTurn): VoiceSource | null {
  if (turn.error !== null) return null;
  if (turn.kind === 'ask') return 'docs';
  return turn.source ?? 'model';
}

function askTurnText(turn: AskTurn): string | null {
  if (turn.reply !== null) return turn.reply;
  if (turn.answer) {
    if (turn.answer.answer) return plainAnswer(turn.answer.answer);
    const reason = turn.answer.refusal?.reason ?? text(ASK.noAnswer);
    const steps = turn.answer.refusal?.next_steps ?? [];
    return steps.length > 0 ? `${reason}\n- ${steps.join('\n- ')}` : reason;
  }
  if (turn.error) return turn.error === 'not_enabled' ? text(ASK.notEnabled) : `${text(ASK.failed)}: ${turn.error}`;
  return null;
}

/**
 * The questions and answers since the voice mode opened, oldest first: document answers and free replies (this tab's turns) plus
 * petition-drafting messages. The same data the written chat shows, so voice and text never disagree.
 */
export function buildVoiceTurns(askTurns: AskTurn[], messages: ChatMessage[], since: string): VoiceTurn[] {
  const fromAsk = askTurns.filter((turn) => turn.at >= since).flatMap((turn): VoiceTurn[] => {
    const answer = askTurnText(turn);
    return [
      { id: `${turn.id}-q`, role: 'user', text: turn.question, at: turn.at, pending: false, failed: false, source: null },
      { id: `${turn.id}-a`, role: 'ai', text: answer ?? '', at: turn.at, pending: answer === null, failed: turn.error !== null, source: answer === null ? null : answerSource(turn) },
    ];
  });
  const fromChat = messages.filter((m) => m.created_at >= since && m.role !== 'system')
    .map((m): VoiceTurn => ({ id: `m${m.id}`, role: m.role === 'user' ? 'user' : 'ai', text: m.content, at: m.created_at, pending: false, failed: false, source: null }));
  return [...fromChat, ...fromAsk].sort((a, b) => a.at.localeCompare(b.at) || (a.role === 'user' ? -1 : 1));
}
