import { useCallback, useEffect, useRef, useState } from 'react';
import { text } from '../../ask/labels';
import { VOICE } from '../voice-labels';

export type SpokenLanguage = 'ta-IN' | 'en-IN';

/** Only this much of a long answer is read aloud; the whole answer is always on screen. */
export const MAX_SPOKEN_CHARS = 500;
const CHUNK_CHARS = 180; // Chrome stops reading a single long utterance after about 15 seconds, so the text is read in short pieces
const TAIL_MS = 500; // the speakers' last sound dies out before the microphone is allowed to listen again

/** Plain text for the voice: no markdown marks or list dashes. */
function cleanForSpeech(value: string): string {
  return value.replace(/[*_#`>]+/g, '').replace(/^\s*[-•]\s+/gm, '').replace(/\s*\[\d+\]/g, '').replace(/\s+/g, ' ').trim();
}

/** Cuts the answer to what is read aloud: at a sentence end where possible. */
function cutForSpeech(value: string, maxChars: number): string {
  const clean = cleanForSpeech(value);
  if (clean.length <= maxChars) return clean;
  const head = clean.slice(0, maxChars);
  const stop = Math.max(head.lastIndexOf('. '), head.lastIndexOf('? '), head.lastIndexOf('! '), head.lastIndexOf('। '));
  return stop > maxChars / 3 ? head.slice(0, stop + 1) : `${head.slice(0, head.lastIndexOf(' ') > 0 ? head.lastIndexOf(' ') : maxChars)}…`;
}

/** Splits text into short pieces at sentence ends. */
function chunkText(clean: string, chunkChars: number): string[] {
  const sentences = clean.match(/[^.!?।]+[.!?।]*\s*/g) ?? [clean];
  const chunks: string[] = [];
  for (const sentence of sentences) {
    const last = chunks[chunks.length - 1];
    if (last !== undefined && last.length + sentence.length <= chunkChars) chunks[chunks.length - 1] = last + sentence;
    else chunks.push(sentence);
  }
  return chunks.map((chunk) => chunk.trim()).filter(Boolean);
}

export function splitForSpeech(value: string, maxChars = MAX_SPOKEN_CHARS, chunkChars = CHUNK_CHARS): string[] {
  return chunkText(cutForSpeech(value, maxChars), chunkChars);
}

/** One piece of the answer and the language it is read in. */
export interface Segment {
  text: string;
  language: SpokenLanguage;
}

/** A run of Tamil words, with the spaces and marks between them (so "த/பெ. கண்ணன்" stays one run). */
const TAMIL_RUN = /([஀-௿]+(?:[\s,.;:()\-/]+[஀-௿]+)*)/;

/**
 * The answer as pieces in reading order, each with its own language: Tamil runs go to a Tamil voice and everything else to an English
 * voice, so a mixed Tamil-English answer is read in full, in both languages.
 */
export function segmentsForSpeech(value: string, maxChars = MAX_SPOKEN_CHARS, chunkChars = CHUNK_CHARS): Segment[] {
  const pieces = cutForSpeech(value, maxChars).split(TAMIL_RUN); // odd positions are the Tamil runs
  return pieces.flatMap((piece, index) => {
    if (!/[\p{L}\p{N}]/u.test(piece)) return [];
    const language: SpokenLanguage = index % 2 === 1 ? 'ta-IN' : 'en-IN';
    return chunkText(piece, chunkChars).map((chunk) => ({ text: chunk, language }));
  });
}

/** The language most of the letters belong to (kept for callers that need one language for a whole text). */
export function languageOf(value: string): SpokenLanguage {
  const tamil = (value.match(/[஀-௿]/g) ?? []).length;
  const latin = (value.match(/[A-Za-z]/g) ?? []).length;
  return tamil > latin ? 'ta-IN' : 'en-IN';
}

function hasVoiceFor(language: SpokenLanguage): boolean {
  const voices = window.speechSynthesis.getVoices();
  if (voices.length === 0) return true; // the list loads late in Chrome: let the browser choose
  const prefix = language.slice(0, 2).toLowerCase();
  return voices.some((voice) => voice.lang.toLowerCase().startsWith(prefix));
}

function pickVoice(language: SpokenLanguage): SpeechSynthesisVoice | null {
  const voices = window.speechSynthesis.getVoices();
  const prefix = language.slice(0, 2).toLowerCase();
  return voices.find((v) => v.lang.replace('_', '-').toLowerCase() === language.toLowerCase())
    ?? voices.find((v) => v.lang.toLowerCase().startsWith(prefix)) ?? null;
}

/**
 * Reads text aloud with the browser's own voices. `speaking` stays true for a moment after the last word so the microphone does not
 * hear the end of the AI's voice. The browser's built-in voices run on this PC (no audio is sent anywhere).
 */
export function useSpeechOutput() {
  const supported = typeof window !== 'undefined' && 'speechSynthesis' in window && typeof SpeechSynthesisUtterance !== 'undefined';
  const [speaking, setSpeaking] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const session = useRef(0);
  const tail = useRef<ReturnType<typeof setTimeout>>();

  const cancel = useCallback(() => {
    session.current += 1;
    clearTimeout(tail.current);
    if (supported) window.speechSynthesis.cancel();
    setSpeaking(false);
  }, [supported]);

  /** Starts reading. Returns false when nothing can be read (no browser support or no voice), with `note` saying why. */
  const speak = useCallback((value: string): boolean => {
    if (!supported) { setNote(text(VOICE.noTts)); return false; }
    const wanted = segmentsForSpeech(value);
    // A piece whose language has no voice on this PC is skipped (and the user is told), never allowed to silence the rest.
    const segments = wanted.filter((segment) => hasVoiceFor(segment.language));
    if (segments.length < wanted.length) setNote(text(VOICE.noTamilVoice));
    if (segments.length === 0) { if (wanted.length === 0) setNote(null); return false; }
    cancel();
    if (segments.length === wanted.length) setNote(null);
    const mine = session.current;
    const finish = () => {
      if (session.current !== mine) return;
      clearTimeout(tail.current);
      tail.current = setTimeout(() => { if (session.current === mine) setSpeaking(false); }, TAIL_MS);
    };
    const readFrom = (index: number) => {
      if (session.current !== mine) return;
      if (index >= segments.length) { finish(); return; }
      const { text: words, language } = segments[index];
      const utterance = new SpeechSynthesisUtterance(words);
      utterance.lang = language;
      const voice = pickVoice(language);
      if (voice) utterance.voice = voice;
      utterance.onend = () => readFrom(index + 1);
      utterance.onerror = (event) => {
        if (event.error === 'interrupted' || event.error === 'canceled') return;
        setNote(text(VOICE.ttsFailed));
        finish();
      };
      window.speechSynthesis.speak(utterance);
    };
    setSpeaking(true);
    readFrom(0);
    return true;
  }, [supported, cancel]);

  useEffect(() => cancel, [cancel]); // leaving the voice mode silences the voice

  return { supported, speaking, note, speak, cancel };
}
