import { useCallback, useState } from 'react';

export type ChatModelId = 'sonnet' | 'opus' | 'haiku';

export interface ChatModelOption { id: ChatModelId; label: string; note: { en: string; ta: string } }

/** The Claude models the user can pick under the message box. Claude is always the model; there is no local-model choice. */
export const CHAT_MODELS: ChatModelOption[] = [
  { id: 'sonnet', label: 'Claude Sonnet', note: { en: 'Balanced: good for most questions and petitions', ta: 'சமநிலை: பெரும்பாலான கேள்விகள், மனுக்களுக்கு ஏற்றது' } },
  { id: 'opus', label: 'Claude Opus', note: { en: 'Deepest thinking, for long or tricky files', ta: 'ஆழமான சிந்தனை: நீண்ட அல்லது சிக்கலான கோப்புகளுக்கு' } },
  { id: 'haiku', label: 'Claude Haiku', note: { en: 'Fastest, for quick questions', ta: 'மிக வேகம்: விரைவான கேள்விகளுக்கு' } },
];

const KEY = 'lawyer-ai.chat-model';
const DEFAULT: ChatModelId = 'sonnet';

function stored(): ChatModelId {
  try {
    const value = window.localStorage.getItem(KEY);
    return CHAT_MODELS.some((m) => m.id === value) ? (value as ChatModelId) : DEFAULT;
  } catch {
    return DEFAULT;
  }
}

/** The picked model, remembered in this browser. Sent with every message so the server uses it for that request. */
export function useChatModel() {
  const [model, setModelState] = useState<ChatModelId>(stored);
  const setModel = useCallback((next: ChatModelId) => {
    setModelState(next);
    try { window.localStorage.setItem(KEY, next); } catch { /* private window: keep the pick for this session only */ }
  }, []);
  return { model, setModel };
}
