import { apiRequest } from '../../../lib/api-client';

export interface ClaudeToken {
  id: number;
  label: string;
  /** Last four characters only: the token itself is never sent to the browser. */
  hint: string;
  active: boolean;
  added_by: string | null;
  created_at: string;
  last_test_at: string | null;
  last_test_ok: boolean | null;
  last_test_note: string | null;
  /** How many people use this token as their own. */
  own_users: number;
}

export interface ClaudeStatus {
  tokens: ClaudeToken[];
  active_id: number | null;
  /** Whose token the whole app is using right now. */
  using: string;
  server_default_set: boolean;
}

export type ClaudeMode = 'shared' | 'own' | 'off';

export interface AppUser {
  username: string;
  role: 'admin' | 'uploader' | 'viewer';
  disabled: boolean;
  /** "app" = created here (can be edited and deleted); "server settings" = from .env (read-only here). */
  source: string;
  created_by: string | null;
  created_at: string | null;
  email: string | null;
  /** shared = the app-wide Claude, own = their own saved token, off = Claude switched off for them. */
  claude_mode: ClaudeMode;
  claude_token_id: number | null;
  claude_token_label: string | null;
}

export interface NewUser {
  username: string;
  password: string;
  role: string;
  email: string;
  claude_mode: ClaudeMode;
  claude_token_id: number | null;
}

export interface UserChanges {
  email?: string;
  role?: string;
  disabled?: boolean;
  password?: string;
  claude_mode?: ClaudeMode;
  claude_token_id?: number | null;
}

const post = (body?: unknown): RequestInit => ({ method: 'POST', body: JSON.stringify(body ?? {}) });

export const adminApi = {
  claude: () => apiRequest<ClaudeStatus>('/api/admin/claude'),
  addToken: (label: string, token: string) => apiRequest<{ id: number }>('/api/admin/claude/tokens', post({ label, token })),
  activate: (id: number) => apiRequest<unknown>(`/api/admin/claude/tokens/${id}/activate`, post()),
  useDefault: () => apiRequest<unknown>('/api/admin/claude/use-default', post()),
  testToken: (id: number) => apiRequest<{ ok: boolean; note: string }>(`/api/admin/claude/tokens/${id}/test`, post()),
  deleteToken: (id: number) => apiRequest<unknown>(`/api/admin/claude/tokens/${id}`, { method: 'DELETE' }),

  users: () => apiRequest<{ items: AppUser[] }>('/api/admin/users'),
  createUser: (user: NewUser) => apiRequest<unknown>('/api/admin/users', post(user)),
  updateUser: (username: string, changes: UserChanges) =>
    apiRequest<unknown>(`/api/admin/users/${encodeURIComponent(username)}`, { method: 'PATCH', body: JSON.stringify(changes) }),
  deleteUser: (username: string) => apiRequest<unknown>(`/api/admin/users/${encodeURIComponent(username)}`, { method: 'DELETE' }),
  changeOwnPassword: (current_password: string, new_password: string) => apiRequest<unknown>('/api/admin/password', post({ current_password, new_password })),
};

export interface LimitWindow { used_percent: number; resets_at: number | null }
export interface MonitorAccount {
  id: number | null;
  label: string;
  active: boolean;
  own_users: number;
  hint: string;
  status: 'Healthy' | 'Warning' | 'Critical' | 'Unknown';
  health: number;
  five_hour: LimitWindow | null;
  seven_day: LimitWindow | null;
  checked_at: number | null;
}
export interface ClaudeMonitor { accounts: MonitorAccount[]; using: string | null; suggestion: string | null; switch_at_percent: number }

export const fetchClaudeMonitor = (refresh = false) => apiRequest<ClaudeMonitor>(`/api/admin/claude/monitor${refresh ? '?refresh=true' : ''}`);
