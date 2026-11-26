import { describe, expect, it } from 'vitest';
import { languageOf, segmentsForSpeech, splitForSpeech, MAX_SPOKEN_CHARS } from './hooks/use-speech-output';
import { answerSource, buildVoiceTurns } from './lib/voice-turns';
import type { AskTurn } from './hooks/use-conversation';

function turn(changes: Partial<AskTurn>): AskTurn {
  return { id: '1', kind: 'chat', question: 'q', at: '2026-01-01T00:00:01.000Z', answer: null, reply: null, source: null, error: null, ...changes };
}

describe('reading answers aloud (text-to-speech)', () => {
  it('removes markdown marks and [n] source markers', () => {
    expect(splitForSpeech('**Rent** is due [1].\n- item')).toEqual(['Rent is due. item']);
  });

  it('reads only the first part of a long answer, cut at a sentence end', () => {
    const long = 'This is a sentence. '.repeat(100);
    const spoken = splitForSpeech(long).join(' ');
    expect(spoken.length).toBeLessThanOrEqual(MAX_SPOKEN_CHARS);
    expect(spoken.endsWith('.')).toBe(true);
  });

  it('gives Tamil words a Tamil voice and the rest an English voice', () => {
    const parts = segmentsForSpeech('The petitioner is மீனாட்சி and she lives in Vellore.');
    expect(parts.map((p) => p.language)).toEqual(['en-IN', 'ta-IN', 'en-IN']);
  });

  it('picks the language most letters belong to', () => {
    expect(languageOf('வணக்கம் நண்பா')).toBe('ta-IN');
    expect(languageOf('hello there')).toBe('en-IN');
  });
});

describe('voice conversation turns', () => {
  it('shows each answer once, with where it came from', () => {
    expect(answerSource(turn({ kind: 'ask' }))).toBe('docs');
    expect(answerSource(turn({ kind: 'chat', source: 'web' }))).toBe('web');
    expect(answerSource(turn({ kind: 'chat', source: 'model' }))).toBe('model');
    expect(answerSource(turn({ kind: 'chat', source: null }))).toBe('model');
    expect(answerSource(turn({ kind: 'ask', error: 'failed' }))).toBeNull();
  });

  it('pairs a question with its answer and marks a waiting answer as pending', () => {
    const turns = buildVoiceTurns([turn({ reply: 'Hi!', source: 'model' }), turn({ id: '2', at: '2026-01-01T00:00:02.000Z' })], [], '2026-01-01T00:00:00.000Z');
    expect(turns.map((t) => [t.role, t.pending])).toEqual([['user', false], ['ai', false], ['user', false], ['ai', true]]);
    expect(turns[1].source).toBe('model');
    expect(turns[3].source).toBeNull(); // still thinking: no source yet
    expect(turns[0].source).toBeNull();
  });

  it('ignores turns from before the voice mode opened', () => {
    expect(buildVoiceTurns([turn({ reply: 'old' })], [], '2026-02-01T00:00:00.000Z')).toEqual([]);
  });
});
