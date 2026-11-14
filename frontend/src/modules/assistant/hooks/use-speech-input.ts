import { useCallback, useEffect, useRef, useState } from 'react';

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
  const speechWindow = window as SpeechWindow;
  return speechWindow.SpeechRecognition ?? speechWindow.webkitSpeechRecognition ?? null;
}

interface UseSpeechInput {
  supported: boolean;
  listening: boolean;
  error: string | null;
  start: (language: SpeechLanguage, onText: (text: string) => void) => void;
  stop: () => void;
}

/** Calls onText with the words heard so far (final and in-progress) each time they change. */
export function useSpeechInput(): UseSpeechInput {
  const [listening, setListening] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const recognition = useRef<Recognition | null>(null);
  const supported = recognitionClass() !== null;

  const stop = useCallback(() => recognition.current?.stop(), []);

  const start = useCallback((language: SpeechLanguage, onText: (text: string) => void) => {
    const Recognizer = recognitionClass();
    if (!Recognizer) return;
    recognition.current?.stop();
    const instance = new Recognizer();
    instance.lang = language;
    instance.continuous = true;
    instance.interimResults = true;
    instance.onresult = (event) => {
      let heard = '';
      for (let i = 0; i < event.results.length; i += 1) heard += event.results[i][0].transcript;
      onText(heard.trim());
    };
    instance.onerror = (event) => setError(ERRORS[event.error] ?? 'Voice input stopped.');
    instance.onend = () => setListening(false);
    setError(null);
    recognition.current = instance;
    instance.start();
    setListening(true);
  }, []);

  useEffect(() => () => recognition.current?.stop(), []);

  return { supported, listening, error, start, stop };
}
