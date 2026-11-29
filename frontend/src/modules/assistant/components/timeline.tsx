import { useEffect, useRef, type ReactNode } from 'react';
import { MsBadge } from '../../../ui/ms-logo';
import { RichText } from '../../../ui/rich-text';
import { Spinner } from '../../../ui/view-states';
import { text } from '../../ask/labels';
import { CHAT } from '../chat-labels';
import type { AskTurn } from '../hooks/use-conversation';
import type { ChatMessage } from '../types';
import { AnswerCard } from './answer-card';

type Item =
  | { kind: 'message'; at: string; message: ChatMessage }
  | { kind: 'ask'; at: string; turn: AskTurn };

function UserBubble({ content }: { content: string }) {
  return (
    <div className="flex justify-end">
      <p className="max-w-[80%] whitespace-pre-wrap break-words rounded-2xl rounded-br-md bg-[#0f6cbd] px-4 py-2.5 text-sm leading-6 text-white shadow-sm">{content}</p>
    </div>
  );
}

function Assistant({ children }: { children: ReactNode }) {
  return (
    <div className="flex gap-3">
      <MsBadge size={30} />
      <div className="min-w-0 flex-1 pt-0.5">{children}</div>
    </div>
  );
}

/** A free Claude reply in Claude's own format, marked as not coming from the user's documents. */
function ChatReply({ content }: { content: string }) {
  return (
    <div>
      <RichText text={content} />
      <p className="mt-1.5 text-xs text-[#8a8886]">{text(CHAT.generalAnswer)}</p>
    </div>
  );
}

function Working({ label }: { label: string }) {
  return (
    <Assistant>
      <div className="flex items-center gap-2.5 pt-1 text-sm text-[#424242]" role="status">
        <Spinner size={20} />
        {label}
      </div>
    </Assistant>
  );
}

/** Petition messages (stored) and document answers (this tab) in one timeline, oldest first, newest scrolled into view. */
export function Timeline({ messages, askTurns, working, follow = true, onFollowUp, followUpDisabled = false }:
  { messages: ChatMessage[]; askTurns: AskTurn[]; working: string | null; follow?: boolean; onFollowUp?: (question: string) => void; followUpDisabled?: boolean }) {
  const end = useRef<HTMLDivElement>(null);
  const items: Item[] = [
    ...messages.map((message): Item => ({ kind: 'message', at: message.created_at, message })),
    ...askTurns.map((turn): Item => ({ kind: 'ask', at: turn.at, turn })),
  ].sort((a, b) => a.at.localeCompare(b.at));

  useEffect(() => {
    if (follow) end.current?.scrollIntoView({ block: 'end', behavior: 'smooth' }); // a read-only shared page starts at the top instead
  }, [items.length, working, askTurns.map((t) => (t.answer || t.reply || t.error ? 1 : 0)).join('')]);

  return (
    <div className="mx-auto w-full max-w-3xl space-y-6 py-2" aria-live="polite">
      {items.map((item) =>
        item.kind === 'message' ? (
          item.message.role === 'user' ? <UserBubble key={`m${item.message.id}`} content={item.message.content} /> : (
            <Assistant key={`m${item.message.id}`}>
              <RichText text={item.message.content} />
            </Assistant>
          )
        ) : (
          <div key={`a${item.turn.id}`} className="space-y-6">
            <UserBubble content={item.turn.question} />
            {item.turn.reply !== null ? (
              <Assistant><ChatReply content={item.turn.reply} /></Assistant>
            ) : item.turn.answer || item.turn.error ? (
              <Assistant>
                {/* suggestions only under the newest turn: older ones are history */}
                <AnswerCard answer={item.turn.answer} error={item.turn.error} followUpDisabled={followUpDisabled}
                  onFollowUp={item.turn === askTurns[askTurns.length - 1] ? onFollowUp : undefined} />
              </Assistant>
            ) : <Working label={text(CHAT.thinking)} />}
          </div>
        ),
      )}
      {working && <Working label={working} />}
      <div ref={end} />
    </div>
  );
}
