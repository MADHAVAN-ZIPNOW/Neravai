import { useEffect, useState } from 'react';
import { ApiError } from '../../../lib/api-client';
import { askDocuments, listModels } from '../services/rag-answers-api';
import type { Exchange, ModelList } from '../types';

const MODEL_KEY = 'ask-model';

function storedModel(): string | null {
  try {
    return localStorage.getItem(MODEL_KEY);
  } catch {
    return null;
  }
}

/** The conversation in this browser tab: each question is answered on its own (the server keeps no chat history). */
export function useAsk() {
  const [exchanges, setExchanges] = useState<Exchange[]>([]);
  const [current, setCurrent] = useState(0);
  const [busy, setBusy] = useState(false);
  const [models, setModels] = useState<ModelList | null>(null);
  const [choice, setChoice] = useState<string | null>(storedModel);

  useEffect(() => {
    listModels().then(setModels).catch(() => setModels(null));
  }, []);

  const pickable = models?.models.filter((m) => m.id !== null) ?? [];
  const model = pickable.some((m) => m.id === choice) ? choice : models?.default ?? null;

  function pickModel(id: string): void {
    setChoice(id);
    try {
      localStorage.setItem(MODEL_KEY, id);
    } catch {
      /* private mode: keep the choice for this tab only */
    }
  }

  async function ask(question: string, replaceIndex?: number): Promise<void> {
    const trimmed = question.trim();
    if (!trimmed || busy) return;
    const index = replaceIndex ?? exchanges.length;
    const pending: Exchange = { question: trimmed, answer: null, error: null };
    setExchanges((list) => (replaceIndex === undefined ? [...list, pending] : list.map((e, i) => (i === index ? pending : e))));
    setCurrent(index);
    setBusy(true);
    let outcome: Exchange;
    try {
      outcome = { ...pending, answer: await askDocuments(trimmed, model) };
    } catch (error) {
      const message = error instanceof ApiError && error.status === 404 ? 'not_enabled' : error instanceof Error ? error.message : 'failed';
      outcome = { ...pending, error: message };
    }
    setExchanges((list) => list.map((e, i) => (i === index ? outcome : e)));
    setBusy(false);
  }

  function reset(): void {
    if (busy) return;
    setExchanges([]);
    setCurrent(0);
  }

  return { exchanges, current, setCurrent, busy, ask, reset, models: pickable, model, pickModel, provider: models?.provider ?? null };
}
