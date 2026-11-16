import { createContext, useContext, type ReactNode } from 'react';
import { useChatSessions } from './use-chat-sessions';

type ChatSessionsValue = ReturnType<typeof useChatSessions>;

const ChatSessionsContext = createContext<ChatSessionsValue | null>(null);

/** One shared chat list, so the sidebar (on every page) and the assistant page always show the same chats. */
export function ChatSessionsProvider({ children }: { children: ReactNode }) {
  return <ChatSessionsContext.Provider value={useChatSessions()}>{children}</ChatSessionsContext.Provider>;
}

export function useSharedChatSessions(): ChatSessionsValue {
  const value = useContext(ChatSessionsContext);
  if (!value) throw new Error('useSharedChatSessions needs a ChatSessionsProvider');
  return value;
}
