import { PagerBar } from '../../../ui/pager';
import type { useAsk } from '../hooks/use-ask';
import { LABELS, text } from '../labels';
import { EmptyState } from './empty-state';
import { ExchangeView } from './exchange-view';

/** "Ask documents" mode of the chat: one question and its checked answer at a time; Prev / Next between earlier questions. */
export function AskPane({ chat, name }: { chat: ReturnType<typeof useAsk>; name: string }) {
  const exchange = chat.exchanges[chat.current];
  if (!exchange) return <EmptyState name={name} disabled={chat.busy} onAsk={(q) => void chat.ask(q)} />;
  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="min-h-0 flex-1">
        <ExchangeView exchange={exchange} onRetry={() => void chat.ask(exchange.question, chat.current)} />
      </div>
      {chat.exchanges.length > 1 && (
        <PagerBar page={chat.current + 1} pageCount={chat.exchanges.length} label={text(LABELS.question)} onChange={(page) => chat.setCurrent(page - 1)} />
      )}
    </div>
  );
}
