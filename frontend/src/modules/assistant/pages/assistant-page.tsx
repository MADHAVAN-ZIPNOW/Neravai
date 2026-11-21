import { useCallback, useEffect, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { useAuth } from '../../../hooks/use-auth';
import { useUiLanguage } from '../../../hooks/ui-language';
import { ConfirmDialog } from '../../../ui/confirm-dialog';
import { MsLogo } from '../../../ui/ms-logo';
import { AskPane } from '../../ask/components/ask-pane';
import { Composer } from '../../ask/components/composer';
import { useAsk } from '../../ask/hooks/use-ask';
import { LABELS as ASK, text } from '../../ask/labels';
import { CasePanel } from '../components/case-panel';
import { DebugModal } from '../components/debug-modal';
import { DraftPane } from '../components/draft-pane';
import { EditCaseDialog } from '../components/edit-case-dialog';
import { FluentChatList } from '../components/fluent-chat-list';
import { ModeSwitch, type ChatMode } from '../components/mode-switch';
import { CHAT } from '../chat-labels';
import { useSharedChatSessions } from '../hooks/chat-sessions-context';
import { useChat } from '../hooks/use-chat';
import { useModelStatus } from '../hooks/use-model-status';
import { assistantApi } from '../services/assistant-api';

const FLUENT_FONT = { fontFamily: '"Segoe UI", "Segoe UI Variable Text", "Noto Sans Tamil", system-ui, sans-serif' };

/** The one Lawyer AI chat, Microsoft Fluent style: "Draft petition" (case facts -> petition) or "Ask documents" (answers with exact quotes). */
export function AssistantPage() {
  useUiLanguage();
  const { credentials } = useAuth();
  const name = credentials?.username ?? '';
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const mode: ChatMode = params.get('mode') === 'ask' ? 'ask' : 'draft';
  const chatParam = Number(params.get('chat'));
  const activeId = Number.isInteger(chatParam) && chatParam > 0 ? chatParam : null;
  const go = useCallback((next: { mode?: ChatMode; chat?: number | null }) => {
    const m = next.mode ?? mode;
    const c = next.chat === undefined ? activeId : next.chat;
    navigate(`/assistant?mode=${m}${c ? `&chat=${c}` : ''}`, { replace: true });
  }, [mode, activeId, navigate]);

  const sessions = useSharedChatSessions();
  const model = useModelStatus();
  const draft = useChat(activeId, sessions.reload);
  const ask = useAsk();
  const view = draft.detail?.case ?? null;
  const [editing, setEditing] = useState(false);
  const [advanced, setAdvanced] = useState(false);
  const [confirmClear, setConfirmClear] = useState(false);
  const draftBusy = draft.busy !== 'idle';

  useEffect(() => {
    if (mode === 'draft' && activeId === null && sessions.chats.length > 0) go({ chat: sessions.chats[0].id });
  }, [mode, activeId, sessions.chats, go]);

  const newChat = useCallback(async () => {
    if (mode === 'ask') {
      ask.reset();
      return;
    }
    const created = await sessions.create();
    if (created) go({ chat: created.id });
  }, [mode, ask, sessions, go]);

  const connected = model.state === 'ready';
  const [pending, setPending] = useState<string | null>(null); // first message of a brand-new chat: sent once that chat is open

  useEffect(() => {
    if (pending !== null && activeId !== null && draft.detail !== null) {
      setPending(null);
      void draft.send(pending);
    }
  }, [pending, activeId, draft]);

  const sendDraft = async (message: string) => {
    if (activeId !== null) {
      void draft.send(message);
      return;
    }
    const created = await sessions.create();
    if (!created) return;
    setPending(message);
    go({ chat: created.id });
  };

  return (
    <div className="flex h-full min-h-0 flex-col pt-4" style={FLUENT_FONT}>
      <div className="flex min-h-0 flex-1 flex-col overflow-hidden rounded-2xl border border-[#e1dfdd] bg-white shadow-sm">
        <header className="flex shrink-0 flex-wrap items-center gap-3 border-b border-[#e1dfdd] bg-[#faf9f8] px-4 py-2">
          <MsLogo size={20} />
          <h1 className="text-base font-semibold text-[#201f1e]">{text(CHAT.title)}</h1>
          <ModeSwitch mode={mode} onChange={(m) => go({ mode: m })} disabled={draftBusy || ask.busy} />
          <button type="button" onClick={() => void newChat()} disabled={draftBusy || ask.busy}
            className="ml-auto rounded-full border border-[#c8c6c4] bg-white px-3 py-1 text-xs font-medium text-[#323130] hover:bg-[#f3f2f1] disabled:opacity-50">
            {text(CHAT.newChat)}
          </button>
        </header>
        <div className="flex shrink-0 flex-wrap items-center gap-x-4 gap-y-1 border-b border-[#edebe9] px-4 py-1.5 text-xs text-[#605e5c]">
          <span>
            {text(CHAT.claude)}: <strong className="text-[#323130]">{text(CHAT.account)}</strong>{' '}
            {connected ? <span className="text-[#107c10]">✓ {text(CHAT.connected)}</span> : <span className="text-[#a4262c]">{text(CHAT.notConnected)}</span>}
          </span>
          {mode === 'ask' ? <span>{text(ASK.status)}</span> : (
            <>
              <span className="truncate">{view?.template ? `${view.template.template_name} · v${view.template.version}` : text(CHAT.noTemplate)}</span>
              {view && <button type="button" onClick={() => setEditing(true)} disabled={draftBusy} className="ml-auto text-[#0078d4] hover:underline">{text(CHAT.editCase)}</button>}
            </>
          )}
        </div>

        <div className={`grid min-h-0 flex-1 ${mode === 'draft' ? 'lg:grid-cols-[14rem_minmax(0,1fr)_19rem]' : ''}`}>
          {mode === 'draft' && (
            <div className="hidden min-h-0 border-r border-[#edebe9] p-2 lg:block">
              <FluentChatList chats={sessions.chats} activeId={activeId} onSelect={(id) => go({ chat: id })} />
            </div>
          )}
          <div className="min-h-0 px-4 py-4">
            {mode === 'draft' ? <DraftPane chat={draft} name={name} /> : <AskPane chat={ask} name={name} />}
          </div>
          {mode === 'draft' && (
            <div className="hidden min-h-0 border-l border-[#edebe9] bg-[#faf9f8] p-3 lg:block">
              {view ? (
                <CasePanel view={view} busy={draftBusy} onPickTemplate={(id) => void draft.selectTemplate(id)} onChangeTemplate={() => void draft.send('another version')}
                  onEdit={() => setEditing(true)} onOpenAdvanced={() => setAdvanced(true)} onGenerate={() => void draft.generate()}
                  onDownload={() => void draft.download('docx')} onDownloadPdf={() => void draft.download('pdf')} onClear={() => setConfirmClear(true)} />
              ) : (
                <p className="text-sm text-[#605e5c]">{text(CHAT.draftIntro)}</p>
              )}
            </div>
          )}
        </div>

        <div className="shrink-0 border-t border-[#e1dfdd] bg-white px-4 pb-3 pt-3">
          {mode === 'draft' ? (
            <Composer busy={draftBusy || !connected} onSend={(q) => void sendDraft(q)} models={[]} model={null} onModel={() => undefined}
              placeholder={CHAT.draftPlaceholder} onAttach={activeId ? (file) => assistantApi.attachmentText(activeId, file) : undefined} />
          ) : (
            <Composer busy={ask.busy} onSend={(q) => void ask.ask(q)} models={ask.models} model={ask.model} onModel={ask.pickModel} />
          )}
        </div>
      </div>

      {editing && view && (
        <EditCaseDialog view={view} saving={draft.busy === 'saving'} error={draft.notice?.kind === 'error' ? draft.notice.text : null}
          onSave={draft.edit} onClose={() => setEditing(false)} />
      )}
      {advanced && view && <DebugModal view={view} onClose={() => setAdvanced(false)} />}
      {confirmClear && (
        <ConfirmDialog title="Clear chat" message="This removes the messages of this chat. The case details are kept." confirmLabel="Clear chat"
          busy={draftBusy} onCancel={() => setConfirmClear(false)} onConfirm={() => { setConfirmClear(false); void draft.clear(); }} />
      )}
    </div>
  );
}
