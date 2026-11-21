import { useEffect, useRef } from 'react';
import { MsBadge, WorkingMark } from '../../../ui/ms-logo';
import { text } from '../../ask/labels';
import { EmptyState } from '../../ask/components/empty-state';
import { CHAT, DRAFT_SUGGESTIONS } from '../chat-labels';
import type { useChat } from '../hooks/use-chat';
import type { ChatMessage, Notice } from '../types';

const NOTICE_TONES: Record<Notice['kind'], string> = {
  ok: 'border-[#9fd89f] bg-[#dff6dd] text-[#0e700e]',
  warn: 'border-[#ffe8a3] bg-[#fff4ce] text-[#835b00]',
  error: 'border-[#f1bbbc] bg-[#fde7e9] text-[#a4262c]',
};

function Bubble({ message }: { message: ChatMessage }) {
  if (message.role === 'user') {
    return (
      <li className="flex justify-end">
        <p className="max-w-[80%] whitespace-pre-wrap break-words rounded-2xl rounded-br-md bg-[#deecf9] px-4 py-2.5 text-sm leading-6 text-[#201f1e]">
          {message.content}
        </p>
      </li>
    );
  }
  return (
    <li className="flex gap-3">
      <MsBadge size={30} />
      <p className="min-w-0 max-w-[85%] whitespace-pre-wrap break-words pt-1 text-sm leading-6 text-[#201f1e]">{message.content}</p>
    </li>
  );
}

/** "Draft petition" mode: the conversation with Claude about the case facts, ending in a generated petition. */
export function DraftPane({ chat, name }: { chat: ReturnType<typeof useChat>; name: string }) {
  const end = useRef<HTMLDivElement>(null);
  const view = chat.detail?.case ?? null;
  const sending = chat.busy === 'sending';

  useEffect(() => {
    end.current?.scrollIntoView({ block: 'end', behavior: 'smooth' });
  }, [chat.messages.length, sending]);

  return (
    <div className="flex h-full min-h-0 flex-col">
      {chat.notice && (
        <div role="status" className={`mb-2 flex shrink-0 items-center justify-between gap-3 rounded-lg border px-3 py-1.5 text-sm ${NOTICE_TONES[chat.notice.kind]}`}>
          <span className="line-clamp-2 break-words" title={chat.notice.text}>{chat.notice.text}</span>
          <button type="button" onClick={chat.dismissNotice} className="shrink-0 text-xs font-semibold underline">{text(CHAT.dismiss)}</button>
        </div>
      )}
      {chat.messages.length === 0 && !sending ? (
        <EmptyState name={name} disabled={chat.busy !== 'idle'} onAsk={(q) => void chat.send(q)} intro={CHAT.draftIntro} suggestions={DRAFT_SUGGESTIONS} />
      ) : (
        <div className="min-h-0 flex-1 overflow-y-auto pr-1">
          <ul aria-live="polite" aria-label="Chat messages" className="mx-auto max-w-3xl space-y-5 py-2">
            {chat.messages.map((message) => <Bubble key={message.id} message={message} />)}
            {sending && (
              <li className="flex items-center gap-3 text-sm text-[#605e5c]" role="status">
                <WorkingMark size={24} />
                {text(CHAT.working)}
              </li>
            )}
          </ul>
          <div ref={end} />
        </div>
      )}
      {view?.can_generate && (
        <div className="mx-auto mt-2 flex w-full max-w-3xl shrink-0 flex-wrap items-center justify-between gap-2 rounded-xl border border-[#9fd89f] bg-[#dff6dd] px-4 py-2 text-sm text-[#0e700e]">
          <span>{text(CHAT.ready)}</span>
          <button
            type="button"
            onClick={() => void chat.generate()}
            disabled={chat.busy !== 'idle'}
            className="rounded-full bg-[#107c10] px-4 py-1.5 text-sm font-semibold text-white hover:bg-[#0e700e] disabled:opacity-50"
          >
            {text(CHAT.generate)}
          </button>
        </div>
      )}
    </div>
  );
}
