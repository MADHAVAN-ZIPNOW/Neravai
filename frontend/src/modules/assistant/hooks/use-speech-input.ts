import { useCallback, useEffect, useRef, useState } from 'react';
import { desktopBridge } from '../../../lib/desktop-bridge';

/**
 * Voice input with the browser's own speech recognition (Chrome and Edge).
 * PRIVACY: the browser sends the audio to its vendor's servers (Google or Microsoft). It is not processed on this PC.
 */
export type SpeechLanguage = 'ta-IN' | 'en-IN';

interface RecognitionAlternative {
  transcript: string;
}
interface RecognitionResult {
  isFinal: boolean;
  0: RecognitionAlternative;
}
interface RecognitionEvent {
  resultIndex: number;
  results: ArrayLike<RecognitionResult>;
}
interface Recognition {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  onresult: ((event: RecognitionEvent) => void) | null;
  onerror: ((event: { error: string }) => void) | null;
  onend: (() => void) | null;
  onspeechstart: (() => void) | null;
  start: () => void;
  stop: () => void;
}
type RecognitionConstructor = new () => Recognition;
type SpeechWindow = Window & { SpeechRecognition?: RecognitionConstructor; webkitSpeechRecognition?: RecognitionConstructor };

const ERRORS: Record<string, string> = {
  'not-allowed': 'The microphone is blocked. Allow it in the browser address bar.',
  'service-not-allowed': 'The microphone is blocked. Allow it in the browser address bar.',
  'no-speech': 'No speech was heard. Try again.',
  'audio-capture': 'No microphone was found.',
  network: 'Voice needs an internet connection.',
};

function recognitionClass(): RecognitionConstructor | null {
  // The desktop app (Electron) has no speech service behind this API: report "not supported" instead of a misleading network error.
  if (desktopBridge()) return null;
  const speechWindow = window as SpeechWindow;
  return speechWindow.SpeechRecognition ?? speechWindow.webkitSpeechRecognition ?? null;
}

/** What was heard: `final` is confirmed text, `interim` is the live guess for the words still being spoken. */
export interface SpeechParts {
  final: string;
  interim: string;
}

/** Errors that mean listening cannot simply be restarted (blocked, no microphone, offline). */
const FATAL = new Set(['not-allowed', 'service-not-allowed', 'audio-capture', 'network']);

interface UseSpeechInput {
  supported: boolean;
  listening: boolean;
  error: string | null;
  /** True when the error is one a restart cannot fix. 'no-speech' is not: the caller may just listen again. */
  fatal: boolean;
  /** True once the browser's recogniser has detected a voice in this listening round. */
  hearing: boolean;
  /** How many listening rounds in a row ended with no speech (the microphone hears nothing). */
  silentRounds: number;
  start: (language: SpeechLanguage, onText: (text: string, parts: SpeechParts) => void) => void;
  stop: () => void;
}

/** Calls onText with the words heard so far (final and in-progress) each time they change. */
export function useSpeechInput(): UseSpeechInput {
  const [listening, setListening] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [fatal, setFatal] = useState(false);
  const [hearing, setHearing] = useState(false);
  const [silentRounds, setSilentRounds] = useState(0);
  const recognition = useRef<Recognition | null>(null);
  const supported = recognitionClass() !== null;

  const stop = useCallback(() => recognition.current?.stop(), []);

  const start = useCallback((language: SpeechLanguage, onText: (text: string, parts: SpeechParts) => void) => {
    const Recognizer = recognitionClass();
    if (!Recognizer) return;
    recognition.current?.stop();
    const instance = new Recognizer();
    instance.lang = language;
    instance.continuous = true;
    instance.interimResults = true;
    instance.onspeechstart = () => setHearing(true);
    instance.onresult = (event) => {
      setSilentRounds(0);
      setHearing(true);
      let confirmed = '';
      let guess = '';
      for (let i = 0; i < event.results.length; i += 1) {
        if (event.results[i].isFinal) confirmed += event.results[i][0].transcript;
        else guess += event.results[i][0].transcript;
      }
      onText(`${confirmed}${guess}`.trim(), { final: confirmed.trim(), interim: guess.trim() });
    };
    instance.onerror = (event) => {
      if (event.error === 'aborted') return; // we stopped it ourselves
      if (event.error === 'no-speech') setSilentRounds((rounds) => rounds + 1);
      setError(ERRORS[event.error] ?? 'Voice input stopped.');
      setFatal(FATAL.has(event.error));
    };
    // A late 'end' from an instance we already replaced must not switch the new one off.
    instance.onend = () => { if (recognition.current === instance) setListening(false); };
    setError(null);
    setFatal(false);
    setHearing(false);
    recognition.current = instance;
    instance.start();
    setListening(true);
  }, []);

  useEffect(() => () => recognition.current?.stop(), []);

  return { supported, listening, error, fatal, hearing, silentRounds, start, stop };
}
