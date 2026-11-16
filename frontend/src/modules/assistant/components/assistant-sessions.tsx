import { useCallback } from 'react';
import { useLocation, useNavigate, useSearchParams } from 'react-router-dom';
import { useSharedChatSessions } from '../hooks/chat-sessions-context';
import { ChatSidebar } from './chat-sidebar';

export const ASSISTANT_PATH = '/assistant';

/** The sessions list shown in the app sidebar on every page; picking a chat opens it in the assistant. */
export function AssistantSessions() {
  const sessions = useSharedChatSessions();
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const [params] = useSearchParams();
  const chatParam = Number(params.get('chat'));
  const activeId = pathname === ASSISTANT_PATH && chatParam > 0 ? chatParam : null;

  const open = useCallback((id: number) => navigate(`${ASSISTANT_PATH}?chat=${id}`), [navigate]);
  const newChat = useCallback(async () => {
    const created = await sessions.create();
    if (created) open(created.id);
  }, [sessions, open]);

  return <ChatSidebar chats={sessions.chats} activeId={activeId} disabled={false} onSelect={open} onNew={() => void newChat()} />;
}
