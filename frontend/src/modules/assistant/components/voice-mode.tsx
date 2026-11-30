import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useUiLanguage } from '../../../hooks/ui-language';
import { text } from '../../ask/labels';
import { useMicLevel } from '../hooks/use-mic-level';
import { useMicPermission } from '../hooks/use-mic-permission';
import { useSpeechOutput } from '../hooks/use-speech-output';
import { useSpeechInput, type SpeechLanguage, type SpeechParts } from '../hooks/use-speech-input';
import type { VoiceTurn } from '../lib/voice-turns';
import { VOICE } from '../voice-labels';
import { VoiceOrb, type OrbState } from './voice-orb';

const SILENCE_MS = 700; // only grey (unconfirmed) words heard: send after this much silence
const FINAL_MS = 100; // all words confirmed (black): send almost immediately
const SOURCE_LABEL = { docs: VOICE.sourceDocs, web: VOICE.sourceWeb, model: VOICE.sourceModel } as const;

interface VoiceModeProps {
  /** True while the question is being answered. */
  busy: boolean;
  /** The questions and answers of this voice session, oldest first. */
  turns: VoiceTurn[];
  onSend: (question: string) => void;
  onClose: () => void;
}

const LANGUAGES: { value: SpeechLanguage; label: string }[] = [{ value: 'en-IN', label: 'English' }, { value: 'ta-IN', label: 'தமிழ்' }];

/**
 * Full-screen, hands-free voice conversation: speak, and as soon as the words are confirmed the question is sent, the answer shows as text and is read aloud,
 * then the microphone listens again. The microphone is off while the AI speaks (so it never hears itself); Interrupt cuts the voice short.
 */
export function VoiceMode({ busy, turns, onSend, onClose }: VoiceModeProps) {
  const uiLanguage = useUiLanguage();
  const mic = useSpeechInput();
  const permission = useMicPermission();
  const tts = useSpeechOutput();
  const [spoken, setSpoken] = useState<ReadonlySet<string>>(new Set());
  const [language, setLanguage] = useState<SpeechLanguage>(uiLanguage === 'ta' ? 'ta-IN' : 'en-IN');
  const [muted, setMuted] = useState(false);
  const [parts, setParts] = useState<SpeechParts>({ final: '', interim: '' });
  const silence = useRef<ReturnType<typeof setTimeout>>();
  const heard = useRef('');
  // After we stop the recogniser, the browser still delivers one last result with the same words. It must not be sent a second time.
  const ignoreResults = useRef(false);
  const { supported, listening, error, fatal, hearing, silentRounds, start, stop } = mic;
  const { status: micStatus, request: requestMic } = permission;
  const micReady = micStatus === 'granted';
  const { level, device } = useMicLevel(micReady && !muted);
  const blocked = micStatus !== 'granted' && micStatus !== 'checking';
  const transcript = `${parts.final} ${parts.interim}`.trim();
  const end = useRef<HTMLDivElement>(null);
  const [stalled, setStalled] = useState(false);
  const [gotText, setGotText] = useState(false); // words have arrived at least once, so the speech service demonstrably works

  const halt = useCallback(() => {
    ignoreResults.current = true;
    clearTimeout(silence.current);
    heard.current = '';
    stop();
  }, [stop]);

  const submitHeard = useCallback(() => {
    const question = heard.current.trim();
    if (!question) return;
    halt();
    setParts({ final: '', interim: '' }); // the question moves into the conversation list below
    onSend(question);
  }, [halt, onSend]);

  const onText = useCallback((value: string, next: SpeechParts) => {
    if (ignoreResults.current) return;
    heard.current = value;
    if (value.trim()) setGotText(true);
    setParts(next);
    clearTimeout(silence.current);
    if (!value.trim()) return;
    // Everything is confirmed (the text turned black): send at once. Otherwise wait only a short moment of silence.
    silence.current = setTimeout(submitHeard, next.interim ? SILENCE_MS : FINAL_MS);
  }, [submitHeard]);

  // Answers that have arrived but not been read aloud yet. The mic stays off until they are read (or skipped).
  const unspoken = useMemo(() => turns.filter((turn) => turn.role === 'ai' && !turn.pending && !spoken.has(turn.id)), [turns, spoken]);
  const unspokenKey = unspoken.map((turn) => turn.id).join(',');
  const { speak, cancel: stopVoice } = tts;
  useEffect(() => {
    if (unspoken.length === 0) return;
    setSpoken((previous) => new Set([...previous, ...unspoken.map((turn) => turn.id)]));
    const latest = unspoken[unspoken.length - 1];
    if (!latest.failed && latest.text) speak(latest.text); // only the newest answer is read; failures are shown, never read
  }, [unspokenKey, speak]); // eslint-disable-line react-hooks/exhaustive-deps

  const voiceBusy = tts.speaking || unspoken.length > 0;

  // Ask for the microphone as soon as the voice mode opens.
  useEffect(() => { void requestMic(); }, [requestMic]);

  // Listen whenever the mic is free: allowed, not muted, not waiting for an answer, and not stopped by a real error.
  // A quiet moment ('no-speech') is not a real error: listening simply starts again.
  useEffect(() => {
    if (!supported || !micReady || muted || busy || voiceBusy || listening || fatal) return;
    ignoreResults.current = false; // a fresh listening round: its words count again
    start(language, onText);
  }, [supported, micReady, muted, busy, voiceBusy, listening, fatal, language, onText, start]);

  useEffect(() => {
    if (muted || busy || voiceBusy) halt();
  }, [muted, busy, voiceBusy, halt]);

  // A new language applies to the next listening round.
  // (Skipped on first render: halting then would make the first listening round ignore everything you say.)
  const lastLanguage = useRef(language);
  useEffect(() => {
    if (lastLanguage.current === language) return;
    lastLanguage.current = language;
    halt();
  }, [language, halt]);

  // The browser detected a voice but its speech service sent back no words for 6 s: say so instead of waiting silently.
  useEffect(() => {
    setStalled(false);
    if (!hearing || transcript || gotText) return undefined;
    const timer = setTimeout(() => setStalled(true), 6000);
    return () => clearTimeout(timer);
  }, [hearing, transcript, gotText, listening]);

  useEffect(() => { end.current?.scrollIntoView?.({ behavior: 'smooth', block: 'end' }); }, [turns, transcript]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => { if (event.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    return () => { window.removeEventListener('keydown', onKey); clearTimeout(silence.current); };
  }, [onClose]);

  const state: OrbState = blocked ? 'muted' : tts.speaking ? 'speaking' : busy ? 'thinking' : muted ? 'muted' : listening ? 'listening' : 'idle';
  const status = blocked ? VOICE.muted : micStatus === 'checking' ? VOICE.checking : tts.speaking ? VOICE.speaking : muted ? VOICE.muted : busy ? VOICE.thinking : listening ? (hearing ? VOICE.hearing : VOICE.listening) : VOICE.speakPrompt;

  return (
    <div role="dialog" aria-modal="true" aria-label={text(VOICE.title)}
      className="absolute inset-0 z-40 flex flex-col items-center bg-gradient-to-b from-white via-[#f3f9ff] to-[#dcebf9] px-6 py-5">
      <header className="flex w-full items-center justify-between">
        <span className="text-sm font-semibold text-[#201f1e]">{text(VOICE.title)}</span>
        <select value={language} onChange={(event) => setLanguage(event.target.value as SpeechLanguage)} aria-label={text(VOICE.language)}
          className="rounded-full border border-[#c8c6c4] bg-white px-3 py-1 text-xs text-[#201f1e]">
          {LANGUAGES.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}
        </select>
      </header>

      <div className="flex min-h-0 w-full max-w-2xl flex-1 flex-col items-center gap-4 overflow-y-auto py-2">
        <div className="my-auto flex w-full flex-col items-center gap-4">
          <button type="button" onClick={stopVoice} disabled={!tts.speaking} aria-label={text(VOICE.interrupt)} title={tts.speaking ? text(VOICE.interrupt) : undefined}
            className="rounded-full disabled:cursor-default">
            <VoiceOrb state={state} />
          </button>
          <p className="text-base font-medium text-[#323130]" aria-live="polite">{text(status)}</p>

          {micReady && !muted && !blocked && (
            <div className="flex w-56 flex-col items-center gap-1" aria-hidden>
              <div className="h-1.5 w-full overflow-hidden rounded-full bg-[#e1dfdd]">
                <div className="h-full rounded-full bg-[#107c10] transition-[width] duration-75" style={{ width: `${Math.round(level * 100)}%` }} />
              </div>
              {device && <span className="max-w-full truncate text-[11px] text-[#605e5c]">🎙 {device}</span>}
            </div>
          )}
          {micReady && !muted && listening && silentRounds >= 2 && !transcript && (
            <p className="max-w-md text-center text-xs text-[#835b00]" role="status">{text(level < 0.03 ? VOICE.noSound : VOICE.noWords)}</p>
          )}
          {stalled && !transcript && (
            <p className="max-w-md text-center text-xs text-[#a4262c]" role="alert">{text(VOICE.noResult)}</p>
          )}
          {tts.note && <p className="max-w-md text-center text-xs text-[#835b00]" role="status">{tts.note}</p>}
          {!supported && <p className="text-sm text-[#a4262c]" role="alert">{text(VOICE.unsupported)}</p>}
          {blocked && (
            <div className="flex flex-col items-center gap-3 text-center" role="alert">
              <p className="max-w-md text-sm text-[#a4262c]">{text(VOICE[micStatus as 'denied' | 'nomic' | 'busy' | 'insecure'])}</p>
              {micStatus !== 'insecure' && (
                <button type="button" onClick={() => void requestMic()} className="rounded-full bg-[#0078d4] px-4 py-1.5 text-sm font-medium text-white hover:bg-[#106ebe]">
                  {text(VOICE.retry)}
                </button>
              )}
            </div>
          )}
          {fatal && error && !blocked && (
            <div className="flex flex-col items-center gap-2 text-center" role="alert">
              <p className="text-sm text-[#a4262c]">{error}</p>
              <button type="button" onClick={() => start(language, onText)} className="rounded-full bg-[#0078d4] px-4 py-1.5 text-sm font-medium text-white hover:bg-[#106ebe]">
                {text(VOICE.retry)}
              </button>
            </div>
          )}

          {turns.map((turn) => turn.role === 'user' ? (
            <section key={turn.id} className="w-full rounded-xl border border-[#e1dfdd] bg-white/80 p-4 text-left">
              <p className="text-[11px] font-semibold uppercase tracking-wide text-[#605e5c]">{text(VOICE.you)}</p>
              <p className="mt-1 whitespace-pre-wrap text-[15px] text-[#201f1e]">{turn.text}</p>
            </section>
          ) : (
            <section key={turn.id} className="w-full rounded-xl border border-[#bcd8f0] bg-white p-4 text-left shadow-sm">
              <div className="flex items-center justify-between">
                <p className="text-[11px] font-semibold uppercase tracking-wide text-[#0078d4]">{text(VOICE.ai)}</p>
                {!turn.pending && !turn.failed && turn.text && (
                  <button type="button" onClick={() => speak(turn.text)} aria-label={text(VOICE.replay)} title={text(VOICE.replay)}
                    className="rounded-full p-1 text-[#0078d4] hover:bg-[#eff6fc]">
                    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
                      <path d="M11 5L6 9H2v6h4l5 4V5zM15.5 8.5a5 5 0 0 1 0 7M18.5 5.5a9 9 0 0 1 0 13" />
                    </svg>
                  </button>
                )}
              </div>
              <p className="mt-1 whitespace-pre-wrap text-[15px] text-[#201f1e]">{turn.pending ? text(VOICE.thinking) : turn.text}</p>
              {turn.source && <p className="mt-1.5 text-xs text-[#8a8886]" data-source={turn.source}>{text(SOURCE_LABEL[turn.source])}</p>}
            </section>
          ))}
          {transcript && (
            <section className="w-full rounded-xl border border-dashed border-[#c8c6c4] bg-white/60 p-4 text-left">
              <p className="text-[11px] font-semibold uppercase tracking-wide text-[#605e5c]">{text(VOICE.live)}</p>
              <p className="mt-1 text-[15px]">
                <span className="text-[#201f1e]">{parts.final}</span>{parts.final && parts.interim ? ' ' : ''}
                <span className="text-[#8a8886]">{parts.interim}</span>
              </p>
            </section>
          )}
          <div ref={end} />
        </div>
      </div>

      <footer className="flex flex-col items-center gap-3">
        <div className="flex items-center gap-6">
          <button type="button" onClick={() => setMuted((value) => !value)} aria-pressed={muted}
            aria-label={text(muted ? VOICE.unmute : VOICE.mute)} title={text(muted ? VOICE.unmute : VOICE.mute)}
            className={`flex h-14 w-14 items-center justify-center rounded-full border shadow-sm transition ${muted ? 'border-[#605e5c] bg-[#605e5c] text-white' : 'border-[#c8c6c4] bg-white text-[#201f1e] hover:bg-[#f3f2f1]'}`}>
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden>
              <rect x="9" y="2" width="6" height="12" rx="3" /><path d="M5 11a7 7 0 0 0 14 0M12 18v4" />{muted && <path d="M3 3l18 18" />}
            </svg>
          </button>
          <button type="button" onClick={onClose} aria-label={text(VOICE.end)} title={text(VOICE.end)}
            className="flex h-14 w-14 items-center justify-center rounded-full bg-[#d13438] text-white shadow-sm transition hover:bg-[#a4262c]">
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" aria-hidden><path d="M6 6l12 12M18 6L6 18" /></svg>
          </button>
        </div>
        <p className="text-[11px] text-[#605e5c]">{text(VOICE.privacy)}</p>
      </footer>
    </div>
  );
}
