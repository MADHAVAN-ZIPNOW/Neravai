import { useCallback, useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Button } from '../../../ui/button';
import { ConfirmDialog } from '../../../ui/confirm-dialog';
import { LoadingView } from '../../../ui/view-states';
import { CasePanel } from '../components/case-panel';
import { ChatSidebar } from '../components/chat-sidebar';
import { DebugModal } from '../components/debug-modal';
import { EditCaseDialog } from '../components/edit-case-dialog';
import { MessageInput } from '../components/message-input';
import { MessagePane } from '../components/message-pane';
import { ModelStatusBadge } from '../components/model-status-badge';
import { TopBar } from '../components/top-bar';
import { useChat } from '../hooks/use-chat';
import { useChatSessions } from '../hooks/use-chat-sessions';
import { useModelStatus } from '../hooks/use-model-status';
import { both, LABELS } from '../labels';
import type { Notice } from '../types';

const NOTICE_STYLES: Record<Notice['kind'], string> = {
  ok: 'border-green-200 bg-green-50 text-green-800',
  warn: 'border-amber-200 bg-amber-50 text-amber-900',
  error: 'border-red-200 bg-red-50 text-red-800',
};

/** ChatGPT-style drafting assistant: chats on the left, the conversation in the middle, the case on the right. */
export function AssistantPage() {
  const sessions = useChatSessions();
  const model = useModelStatus();
  const [params] = useSearchParams();
  const chatParam = Number(params.get('chat'));
  const [activeId, setActiveId] = useState<number | null>(Number.isInteger(chatParam) && chatParam > 0 ? chatParam : null);
  const [editing, setEditing] = useState(false);
  const [advanced, setAdvanced] = useState(false);
  const [confirmClear, setConfirmClear] = useState(false);
  const chat = useChat(activeId, sessions.reload);
  const view = chat.detail?.case ?? null;

  useEffect(() => {
    if (activeId === null && sessions.chats.length > 0) setActiveId(sessions.chats[0].id);
  }, [activeId, sessions.chats]);

  const newChat = useCallback(async () => {
    const created = await sessions.create();
    if (created) setActiveId(created.id);
  }, [sessions]);

  const working = chat.busy !== 'idle';
  const readyForModel = model.state === 'ready';

  return (
    <div className="grid h-full min-h-0 grid-cols-1 gap-3 pt-3 lg:grid-cols-[14rem_minmax(0,1fr)_20rem]">
      <div className="hidden min-h-0 lg:block">
        <ChatSidebar chats={sessions.chats} activeId={activeId} disabled={working} onSelect={setActiveId} onNew={() => void newChat()} />
      </div>

      <section aria-label="Conversation" className="flex min-h-0 flex-col rounded-lg border border-slate-200 bg-white p-3">
        {activeId === null ? (
          <div className="flex h-full flex-col items-center justify-center gap-3 text-center">
            {sessions.loading ? <LoadingView /> : <p className="text-slate-700">{both(LABELS.emptyChat)}</p>}
            <Button onClick={() => void newChat()}>{both(LABELS.newChat)}</Button>
            {sessions.error && <p role="alert" className="text-sm text-red-800">{sessions.error}</p>}
          </div>
        ) : (
          <>
            <TopBar
              view={view}
              busy={chat.busy}
              onNew={() => void newChat()}
              onGenerate={() => void chat.generate()}
              onDownload={() => void chat.download('docx')}
              onDownloadPdf={() => void chat.download('pdf')}
              onClear={() => setConfirmClear(true)}
              onEdit={() => setEditing(true)}
            />
            <div className="flex shrink-0 items-center justify-between gap-2 py-2">
              <ModelStatusBadge state={model.state} thinking={chat.busy === 'sending'} detail={model.message} onRefresh={() => void model.refresh()} />
              {chat.busy === 'generating' && <span className="text-sm text-slate-600">Building the DOCX…</span>}
              {chat.busy === 'exporting' && <span className="text-sm text-slate-600">{both(LABELS.preparingFile)}</span>}
            </div>
            {chat.notice && (
              <div role="status" className={`mb-2 flex shrink-0 items-center justify-between gap-3 rounded-md border px-3 text-sm ${NOTICE_STYLES[chat.notice.kind]}`}>
                <span className="line-clamp-2 break-words py-1" title={chat.notice.text}>{chat.notice.text}</span>
                <button type="button" onClick={chat.dismissNotice} className="min-h-11 shrink-0 px-2 font-medium underline">Dismiss</button>
              </div>
            )}
            <div className="min-h-0 flex-1">
              {chat.detail === null ? <LoadingView /> : <MessagePane messages={chat.messages} />}
            </div>
            {view?.can_generate && (
              <div className="mb-2 flex shrink-0 flex-wrap items-center justify-between gap-2 rounded-md bg-emerald-50 px-3 py-2 text-sm text-emerald-900">
                <span>{both(LABELS.generatePrompt)}</span>
                <Button onClick={() => void chat.generate()} disabled={working}>{LABELS.generate.en}</Button>
              </div>
            )}
            <MessageInput disabled={working || !readyForModel} onSend={(text) => void chat.send(text)} />
            {!readyForModel && <p className="shrink-0 pt-1 text-xs text-rose-800">{model.message || both(LABELS.modelChecking)}</p>}
          </>
        )}
      </section>

      <div className="hidden min-h-0 lg:block">
        {view ? (
          <CasePanel view={view} busy={working} onPickTemplate={(id) => void chat.selectTemplate(id)} onChangeTemplate={() => void chat.send('another version')} onEdit={() => setEditing(true)} onOpenAdvanced={() => setAdvanced(true)} />
        ) : (
          <div className="h-full rounded-lg border border-slate-200 bg-white p-3 text-sm text-slate-600">{both(LABELS.caseDetails)}</div>
        )}
      </div>

      {editing && view && (
        <EditCaseDialog view={view} saving={chat.busy === 'saving'} error={chat.notice?.kind === 'error' ? chat.notice.text : null} onSave={chat.edit} onClose={() => setEditing(false)} />
      )}
      {advanced && view && <DebugModal view={view} onClose={() => setAdvanced(false)} />}
      {confirmClear && (
        <ConfirmDialog
          title={both(LABELS.clearChat)}
          message="This removes the messages of this chat. The case details are kept."
          confirmLabel={LABELS.clearChat.en}
          busy={working}
          onCancel={() => setConfirmClear(false)}
          onConfirm={() => {
            setConfirmClear(false);
            void chat.clear();
          }}
        />
      )}
    </div>
  );
}
