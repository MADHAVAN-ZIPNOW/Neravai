import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { LiveEventsProvider } from './hooks/live-events';
import { RoleProvider } from './hooks/role';
import { useAuth } from './hooks/use-auth';
import { ChatSessionsProvider } from './modules/assistant/hooks/chat-sessions-context';
import { MODULES } from './modules/registry';
import { AppShell } from './ui/app-shell';
import { LoginScreen } from './ui/login-screen';

export function App() {
  const { isAuthenticated } = useAuth();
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
