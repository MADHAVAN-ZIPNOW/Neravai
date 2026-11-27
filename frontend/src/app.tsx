import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { LiveEventsProvider } from './hooks/live-events';
import { RoleProvider } from './hooks/role';
import { useAuth } from './hooks/use-auth';
import { SharedConversationPage } from './modules/assistant/pages/shared-conversation-page';
import { ChatSessionsProvider } from './modules/assistant/hooks/chat-sessions-context';
import { MODULES } from './modules/registry';
import { AppShell } from './ui/app-shell';
import { LoginScreen } from './ui/login-screen';

/** A shared conversation link (/shared/<token>) is a public, read-only page: it is shown without a login and without the rest of the app. */
const SHARED_LINK = /^\/shared\/([A-Za-z0-9._-]{1,100})\/?$/;

export function App() {
  const { isAuthenticated } = useAuth();
  const shared = SHARED_LINK.exec(window.location.pathname);
  if (shared) return <SharedConversationPage token={shared[1]} />;
  if (!isAuthenticated) return <LoginScreen />;

  return (
    <BrowserRouter>
      <RoleProvider>
        <LiveEventsProvider>
          <ChatSessionsProvider>
          <AppShell>
            <Routes>
              {MODULES.flatMap((module) => module.routes).map((route) => (
                <Route key={route.path} path={route.path} element={route.element} />
              ))}
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </AppShell>
          </ChatSessionsProvider>
        </LiveEventsProvider>
      </RoleProvider>
    </BrowserRouter>
  );
}
