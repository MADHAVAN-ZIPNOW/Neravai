import { useCallback, useEffect, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { useAuth } from '../../../hooks/use-auth';
import { useUiLanguage } from '../../../hooks/ui-language';
import { ConfirmDialog } from '../../../ui/confirm-dialog';
import { MsLogo } from '../../../ui/ms-logo';
import { Composer } from '../../ask/components/composer';
import { EmptyState } from '../../ask/components/empty-state';
import { text } from '../../ask/labels';
import { ModelPicker } from '../components/model-picker';
import { CaseCard } from '../components/case-card';
import { DebugModal } from '../components/debug-modal';
import { EditCaseDialog } from '../components/edit-case-dialog';
import { HistoryRail } from '../components/history-rail';
import { ExportDialog } from '../components/export-dialog';
import { ShareMenu } from '../components/share-menu';
import { buildExportTurns, buildTranscript } from '../lib/export-chat';
import { VoiceMode } from '../components/voice-mode';
import { buildVoiceTurns } from '../lib/voice-turns';
import { DocumentStrip } from '../components/document-strip';
import { Timeline } from '../components/timeline';
import { useChatDocuments } from '../hooks/use-chat-documents';
import { CHAT, MIXED_SUGGESTIONS } from '../chat-labels';
import { useSharedChatSessions } from '../hooks/chat-sessions-context';
import { useChat } from '../hooks/use-chat';
import { useChatModel } from '../hooks/use-chat-model';
import { useConversation } from '../hooks/use-conversation';
import { useModelStatus } from '../hooks/use-model-status';
import { assistantApi } from '../services/assistant-api';
import type { Notice } from '../types';

const FLUENT_FONT = { fontFamily: '"Segoe UI", "Segoe UI Variable Text", "Noto Sans Tamil", system-ui, sans-serif' };
const NOTICE_TONES: Record<Notice['kind'], string> = {
  ok: 'border-[#9fd89f] bg-[#dff6dd] text-[#0e700e]', warn: 'border-[#ffe8a3] bg-[#fff4ce] text-[#835b00]', error: 'border-[#f1bbbc] bg-[#fde7e9] text-[#a4262c]',
};

/** The one Lawyer AI chat: the user just talks; each message is routed to petition drafting or to a document answer automatically. */
export function AssistantPage() {
  useUiLanguage();
  const { credentials } = useAuth();
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const chatParam = Number(params.get('chat'));
  const activeId = Number.isInteger(chatParam) && chatParam > 0 ? chatParam : null;
  const open = useCallback((id: number | null) => navigate(id ? `/assistant?chat=${id}` : '/assistant', { replace: true }), [navigate]);

  const sessions = useSharedChatSessions();
  const model = useModelStatus();
  const { model: chosenModel, setModel } = useChatModel();
  const draft = useChat(activeId, sessions.reload, chosenModel);
  const createChat = useCallback(async () => {
    const created = await sessions.create();
    if (created) open(created.id);
    return created ? created.id : null;
  }, [sessions, open]);
  const docs = useChatDocuments(activeId);
  const talk = useConversation(draft, activeId, createChat, chosenModel, docs.scoped ? activeId : null);
  const view = draft.detail?.case ?? null;
  const [editing, setEditing] = useState(false);
  const [advanced, setAdvanced] = useState(false);
  const [confirmClear, setConfirmClear] = useState(false);
  const [voiceSince, setVoiceSince] = useState<string | null>(null);
  const [exporting, setExporting] = useState(false);
  const [shareNote, setShareNote] = useState<string | null>(null);
  useEffect(() => {
    if (!shareNote) return;
    const t = window.setTimeout(() => setShareNote(null), 4000);
    return () => window.clearTimeout(t);
  }, [shareNote]);
  const draftBusy = draft.busy !== 'idle';
  const connected = model.state === 'ready';

  useEffect(() => {
    if (activeId === null && sessions.chats.length > 0) open(sessions.chats[0].id);
  }, [activeId, sessions.chats, open]);

  const hasConversation = draft.messages.length > 0 || talk.askTurns.length > 0;
  const showCase = view !== null && (talk.drafting || view.template !== null || view.status === 'template_choice_needed');
  const voiceTurns = voiceSince ? buildVoiceTurns(talk.askTurns, draft.messages, voiceSince) : [];
  const transcript = buildTranscript(text(CHAT.title), talk.askTurns, draft.messages);
  const working = talk.routing ? text(CHAT.thinking) : draft.busy === 'sending' ? text(CHAT.working) : draft.busy === 'generating' ? 'Building the petition…' : null;

  return (
    <div className="flex h-full min-h-0 flex-col pt-4" style={FLUENT_FONT}>
      <div className="flex min-h-0 flex-1 overflow-hidden rounded-2xl border border-[#e1dfdd] bg-white shadow-[0_2px_8px_rgba(0,0,0,0.06)]">
        <HistoryRail chats={sessions.chats} activeId={activeId} busy={talk.busy} onSelect={(id) => open(id)} onNew={() => { talk.clearAsk(); void createChat(); }} />

        <main className="relative flex min-h-0 min-w-0 flex-1 flex-col">
          <header className="flex shrink-0 items-center gap-3 border-b border-[#edebe9] px-5 py-2.5">
            <MsLogo size={18} />
            <h1 className="text-[15px] font-semibold text-[#201f1e]">{text(CHAT.title)}</h1>
            <span className={`ml-auto flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[11px] font-medium ${connected ? 'bg-[#dff6dd] text-[#0e700e]' : 'bg-[#fde7e9] text-[#a4262c]'}`}>
              <span className={`h-1.5 w-1.5 rounded-full ${connected ? 'bg-[#107c10]' : 'bg-[#a4262c]'}`} aria-hidden />
              Claude · {text(connected ? CHAT.connected : CHAT.notConnected)}
            </span>
            <ShareMenu title={text(CHAT.title)} transcript={transcript} disabled={transcript === '' || talk.busy} onDone={setShareNote} onExport={() => setExporting(true)} />
          </header>
          {shareNote && (
            <div role="status" className="absolute right-5 top-14 z-20 rounded-lg border border-[#9fd89f] bg-[#dff6dd] px-3 py-1.5 text-sm text-[#0e700e] shadow">{shareNote}</div>
          )}

          {showCase && view && (
            <div className="shrink-0 px-5 pt-4">
              <CaseCard view={view} busy={draftBusy} onPickTemplate={(id) => void draft.selectTemplate(id)} onChangeTemplate={() => void draft.send('another version')}
                onEdit={() => setEditing(true)} onGenerate={() => void draft.generate()} onDownload={(kind) => void draft.download(kind)}
                onClear={() => setConfirmClear(true)} onAdvanced={() => setAdvanced(true)} />
            </div>
          )}

          {draft.notice && (
            <div role="status" className={`mx-auto mt-3 flex w-full max-w-3xl shrink-0 items-center justify-between gap-3 rounded-lg border px-3 py-1.5 text-sm ${NOTICE_TONES[draft.notice.kind]}`}>
              <span className="line-clamp-2 break-words">{draft.notice.text}</span>
              <button type="button" onClick={draft.dismissNotice} className="shrink-0 text-xs font-semibold underline">{text(CHAT.dismiss)}</button>
            </div>
          )}

          <div className="min-h-0 flex-1 overflow-y-auto px-5 py-4">
            {hasConversation || working ? (
              <Timeline messages={draft.messages} askTurns={talk.askTurns} working={working} documentNames={docs.names} />
            ) : (
              <EmptyState name={credentials?.username ?? ''} disabled={talk.busy || !connected} onAsk={(q) => void talk.submit(q)}
                intro={CHAT.intro} suggestions={MIXED_SUGGESTIONS} />
            )}
          </div>

          <div className="shrink-0 px-5 pb-4 pt-2">
            <DocumentStrip docs={docs} />
            <Composer busy={talk.busy || !connected} onSend={(q) => void talk.submit(q)} onVoiceMode={() => setVoiceSince(new Date().toISOString())}
              placeholder={CHAT.placeholder} onUploadDocument={activeId ? (file) => void docs.upload(file) : undefined}
              documentAccept={docs.rules?.extensions.join(',')} onAttach={activeId ? (file) => assistantApi.attachmentText(activeId, file) : undefined}
              footer={<ModelPicker value={chosenModel} onChange={setModel} disabled={talk.busy} />} />
          </div>
          {voiceSince && <VoiceMode busy={talk.busy} turns={voiceTurns} onSend={(q) => void talk.submit(q, true)} onClose={() => setVoiceSince(null)} />}
        </main>
      </div>

      {exporting && <ExportDialog title={text(CHAT.title)} turns={buildExportTurns(talk.askTurns, draft.messages)} onClose={() => setExporting(false)} onDone={setShareNote} />}
      {editing && view && (
        <EditCaseDialog view={view} saving={draft.busy === 'saving'} error={draft.notice?.kind === 'error' ? draft.notice.text : null}
          onSave={draft.edit} onClose={() => setEditing(false)} />
      )}
      {advanced && view && <DebugModal view={view} onClose={() => setAdvanced(false)} />}
      {confirmClear && (
        <ConfirmDialog title={text(CHAT.clearChat)} message="This removes the messages of this chat. The case details are kept." confirmLabel={text(CHAT.clearChat)}
          busy={draftBusy} onCancel={() => setConfirmClear(false)} onConfirm={() => { setConfirmClear(false); talk.clearAsk(); void draft.clear(); }} />
      )}
    </div>
  );
}
