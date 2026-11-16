import { useEffect, useRef } from 'react';
import { EmptyView } from '../../../ui/view-states';
import { text, LABELS } from '../labels';
import type { ChatMessage } from '../types';

interface MessagePaneProps {
  messages: ChatMessage[];
}

/** A normal scrolling chat: every message is shown in full, older ones are above, and new ones scroll into view. */
export function MessagePane({ messages }: MessagePaneProps) {
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => {
    end.current?.scrollIntoView({ block: 'end' });
  }, [messages.length]);

  if (messages.length === 0) return <EmptyView title={text(LABELS.emptyChat)} />;

  return (
    <div className="h-full min-h-0 overflow-y-auto pr-1">
      <ul aria-live="polite" aria-label="Chat messages" className="space-y-3 py-1">
        {messages.map((message) => (
          <MessageBubble key={message.id} message={message} />
        ))}
      </ul>
      <div ref={end} />
    </div>
  );
}

function MessageBubble({ message }: { message: ChatMessage }) {
  const mine = message.role === 'user';
  return (
    <li className={`flex ${mine ? 'justify-end' : 'justify-start'}`}>
      <p
        className={`max-w-[85%] whitespace-pre-wrap break-words rounded-lg px-3 py-2 text-sm leading-6 ${mine ? 'bg-blue-700 text-white' : 'bg-slate-100 text-slate-900'}`}
      >
        {message.content}
      </p>
    </li>
  );
}
