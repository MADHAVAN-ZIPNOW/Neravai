import { useEffect, useMemo, useState } from 'react';
import { useUiLanguage } from '../../../hooks/ui-language';
import { apiRequest } from '../../../lib/api-client';
import { MsLogo } from '../../../ui/ms-logo';
import { Spinner } from '../../../ui/view-states';
import { text } from '../../ask/labels';
import { SharedViewProvider } from '../components/artifact-card';
import { Timeline } from '../components/timeline';
import { H } from '../history-labels';
import type { SharedConversation, StoredTurn } from '../history-types';
import type { AskTurn } from '../hooks/use-conversation';
import { displayTitle, when } from '../lib/history-format';
import type { ChatMessage } from '../types';

/**
 * A shared conversation as the existing Timeline wants it: petition turns become chat messages, document answers and general replies become
 * ask turns. Only what was saved is mapped; nothing is asked or generated.
 */
function toTimeline(conversation: Pick<SharedConversation, 'turns'>): { messages: ChatMessage[]; askTurns: AskTurn[] } {
  const messages: ChatMessage[] = [];
  const askTurns: AskTurn[] = [];
  conversation.turns.forEach((turn, index) => {
    if (turn.kind === 'draft') {
      messages.push({ id: String(index * 2), role: 'user', content: turn.question, created_at: turn.at });
      if (turn.reply) messages.push({ id: String(index * 2 + 1), role: 'assistant', content: turn.reply, created_at: new Date(new Date(turn.at).getTime() + 1).toISOString() });
      return;
    }
    askTurns.push({ id: turn.id, kind: turn.kind, question: turn.question, at: turn.at, answer: turn.answer, reply: turn.reply, source: null, error: turn.error });
  });
  return { messages, askTurns };
}

const FLUENT_FONT = { fontFamily: '"Segoe UI", "Segoe UI Variable Text", "Noto Sans Tamil", system-ui, sans-serif' };

/**
 * The page behind a share link: public, read-only, no login and none of the app around it. It shows the questions, the answers and the NAMES of the sources
 * as they were when the owner made the link; the server never sends a document, a quote or the owner's name. Nothing can be asked or changed here.
 */
export function SharedConversationPage({ token }: { token: string }) {
  useUiLanguage();
  const [data, setData] = useState<SharedConversation | null>(null);
  const [gone, setGone] = useState(false);

  useEffect(() => {
    let current = true;
    apiRequest<{ title: string; shared_at: string; turns: StoredTurn[] }>(`/api/v1/shared/${encodeURIComponent(token)}`)
      .then((found) => current && setData({ title: found.title, sharedAt: found.shared_at, turns: found.turns }))
      .catch(() => current && setGone(true)); // every failure looks the same: the link does not work
    return () => {
      current = false;
    };
  }, [token]);

  const timeline = useMemo(() => (data ? toTimeline(data) : null), [data]);

  return (
    <div className="min-h-screen bg-[#faf9f8]" style={FLUENT_FONT}>
      <div className="mx-auto flex min-h-screen w-full max-w-3xl flex-col px-4 py-6">
        <header className="mb-4 flex items-center gap-2.5">
          <MsLogo size={22} />
          <span className="text-lg font-semibold text-[#201f1e]">Lawyer AI</span>
          <span className="ml-auto rounded-full bg-[#eff6fc] px-2.5 py-1 text-[11px] font-semibold text-[#004578]">{text(H.sharedHeading)}</span>
        </header>

        <main className="flex-1 rounded-2xl border border-[#e1dfdd] bg-white p-5 shadow-[0_2px_8px_rgba(0,0,0,0.06)]">
          {gone ? (
            <p role="alert" className="py-10 text-center text-sm text-[#605e5c]">{text(H.sharedGone)}</p>
          ) : !data || !timeline ? (
            <div className="flex justify-center py-10" role="status" aria-label="Loading"><Spinner size={28} /></div>
          ) : (
            <>
              <h1 className="text-lg font-semibold capitalize text-[#201f1e]">{displayTitle(data.title)}</h1>
              <p className="mt-1 text-xs text-[#605e5c]">{text(H.sharedOn)} {when(data.sharedAt)}</p>
              <p className="mt-2 rounded-md bg-[#faf9f8] px-3 py-2 text-xs text-[#605e5c]">{text(H.sharedNote)}</p>
              <div className="mt-5">
                <SharedViewProvider>
                  <Timeline messages={timeline.messages} askTurns={timeline.askTurns} working={null} follow={false} />
                </SharedViewProvider>
              </div>
            </>
          )}
        </main>
      </div>
    </div>
  );
}
