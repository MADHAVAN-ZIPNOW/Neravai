import { useCallback, useEffect, useRef, useState } from 'react';
import { API_BASE_URL, apiRequest, authHeaders } from '../../../lib/api-client';
import { SandOrb, type OrbPhase } from './sand-orb';

/**
 * Full-screen live voice, like the Neravai mobile app and Team Pulse: the sand orb, no menus. It listens by itself (it hears when you stop speaking),
 * the server reads the speech (Whisper: Tamil and English, the language is found from the sound), Claude answers in a few spoken sentences and may
 * search the web first, and one clear voice reads the answer sentence by sentence while the rest is still arriving. Tap the orb to interrupt or to talk.
 */

const CAPTIONS = {
  en: { idle: 'Tap to talk', listening: 'Listening…', thinking: 'Thinking…', speaking: 'Speaking…', tapInterrupt: 'Tap to interrupt', tapDone: 'Tap when you are done', end: 'End',
    micDenied: 'Microphone access is blocked. Allow the microphone for this site, then tap the orb.', noSpeech: 'Speech recognition is not available right now. Please try again in a moment.', failed: 'I could not answer that. Please try again.' },
  ta: { idle: 'பேச தட்டவும்', listening: 'கேட்கிறேன்…', thinking: 'யோசிக்கிறேன்…', speaking: 'பேசுகிறேன்…', tapInterrupt: 'நிறுத்த தட்டவும்', tapDone: 'முடிந்ததும் தட்டவும்', end: 'முடி',
    micDenied: 'மைக்ரோஃபோன் அனுமதி தடுக்கப்பட்டுள்ளது. இந்த தளத்திற்கு அனுமதித்து, பின்னர் தட்டவும்.', noSpeech: 'பேச்சு அறிதல் இப்போது கிடைக்கவில்லை. சிறிது நேரத்தில் மீண்டும் முயற்சிக்கவும்.', failed: 'அதற்கு பதில் சொல்ல முடியவில்லை. மீண்டும் முயற்சிக்கவும்.' },
} as const;

const TAMIL = /[\u0B80-\u0BFF]/;
const SPEECH_ON = 0.045;      // loudness that counts as speech (adjusted to the room's noise)
const START_MS = 120;         // this long above it = you started
const END_MS = 700;           // this long below it after you spoke = you finished: the quick end that makes the reply fast
const NOBODY_MS = 9000;       // nobody spoke at all: stop listening
const MAX_MS = 30000;
const SENTENCE = /^([\s\S]*?[.?!\u0964]+["')\]]*)\s+/;

function spokenText(value: string): string {
  return value.replace(/https?:\/\/\S+/g, '').replace(/[*_`#>|~]/g, '').replace(/\[(\d+)\]/g, '').replace(/\s+/g, ' ').trim();
}

export function VoiceMode({ onClose }: { onClose: () => void }) {
  const [phase, setPhase] = useState<OrbPhase>('idle');
  const [heard, setHeard] = useState('');
  const [reply, setReply] = useState('');
  const [notice, setNotice] = useState<string | null>(null);
  const [lang, setLang] = useState<'en' | 'ta'>(() => (document.documentElement.lang === 'ta' ? 'ta' : 'en'));
  const words = CAPTIONS[lang];
  const [accent, setAccent] = useState<'us' | 'uk'>(() => (localStorage.getItem('voiceAccent') === 'uk' ? 'uk' : 'us'));
  const pickAccent = (next: 'us' | 'uk') => { localStorage.setItem('voiceAccent', next); setAccent(next); };
  const level = useRef(0);
  const alive = useRef(true);
  const phaseRef = useRef<OrbPhase>('idle');
  const first = useRef(true);
  const stream = useRef<MediaStream | null>(null);
  const ctx = useRef<AudioContext | null>(null);
  const analyser = useRef<AnalyserNode | null>(null);
  const recorder = useRef<MediaRecorder | null>(null);
  const loop = useRef(0);
  const abort = useRef<AbortController | null>(null);
  const audio = useRef<HTMLAudioElement | null>(null);
  const queue = useRef<{ urls: Promise<string | null>[]; playing: boolean; done: boolean }>({ urls: [], playing: false, done: false });
  const silentRuns = useRef(0);
  const listenRef = useRef<() => void>(() => undefined);

  const setPhaseBoth = useCallback((next: OrbPhase) => { phaseRef.current = next; setPhase(next); }, []);

  const stopMic = useCallback(() => {
    cancelAnimationFrame(loop.current);
    if (recorder.current && recorder.current.state !== 'inactive') { recorder.current.ondataavailable = null; recorder.current.onstop = null; try { recorder.current.stop(); } catch { /* already stopped */ } }
    recorder.current = null;
    level.current = 0;
  }, []);

  const stopSpeaking = useCallback(() => {
    queue.current = { urls: [], playing: false, done: true };
    if (audio.current) { audio.current.pause(); audio.current.src = ''; audio.current = null; }
  }, []);

  const ensureMic = useCallback(async (): Promise<boolean> => {
    if (stream.current && analyser.current) return true;
    try {
      stream.current = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
    } catch {
      setNotice(words.micDenied);
      return false;
    }
    ctx.current = new AudioContext();
    const source = ctx.current.createMediaStreamSource(stream.current);
    analyser.current = ctx.current.createAnalyser();
    analyser.current.fftSize = 1024;
    source.connect(analyser.current);
    return true;
  }, [words.micDenied]);

  /** Fetches the voice of one sentence at once, so it is ready by the time the one before has been spoken. */
  const voiceFor = useCallback((sentence: string): Promise<string | null> => {
    const text = spokenText(sentence);
    if (!text) return Promise.resolve(null);
    return fetch(`${API_BASE_URL}/api/voice/speak`, {
      method: 'POST', headers: { ...authHeaders(), 'Content-Type': 'application/json' },
      body: JSON.stringify({ text, lang: TAMIL.test(text) ? 'ta' : 'en', accent: localStorage.getItem('voiceAccent') === 'uk' ? 'uk' : 'us' }),
    }).then(async (response) => (response.ok ? URL.createObjectURL(await response.blob()) : null)).catch(() => null);
  }, []);

  const pump = useCallback(() => {
    const q = queue.current;
    if (q.playing || !alive.current) return;
    const next = q.urls.shift();
    if (next === undefined) {
      if (q.done && phaseRef.current === 'speaking') listenRef.current();
      return;
    }
    q.playing = true;
    setPhaseBoth('speaking');
    void next.then((url) => {
      if (!alive.current || queue.current !== q) return;
      if (!url) { q.playing = false; pump(); return; }
      const player = new Audio(url);
      audio.current = player;
      const finish = () => { URL.revokeObjectURL(url); if (queue.current === q) { q.playing = false; pump(); } };
      player.onended = finish;
      player.onerror = finish;
      void player.play().catch(finish);
    });
  }, [setPhaseBoth]);

  const answer = useCallback(async (said: string) => {
    setHeard(said);
    setReply('');
    setPhaseBoth('thinking');
    stopSpeaking();
    const q: { urls: Promise<string | null>[]; playing: boolean; done: boolean } = { urls: [], playing: false, done: false };
    queue.current = q;
    const controller = new AbortController();
    abort.current = controller;
    const reset = first.current;
    first.current = false;
    let full = '';
    let pending = '';
    let held = '';
    let started = false;
    try {
      const response = await fetch(`${API_BASE_URL}/api/chat/voice/stream`, {
        method: 'POST', signal: controller.signal, headers: { ...authHeaders(), 'Content-Type': 'application/json' }, body: JSON.stringify({ message: said, reset }),
      });
      if (!response.ok || !response.body) throw new Error('stream');
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        let cut = buffer.indexOf('\n\n');
        while (cut >= 0) {
          const line = buffer.slice(0, cut).trim();
          buffer = buffer.slice(cut + 2);
          cut = buffer.indexOf('\n\n');
          if (!line.startsWith('data:')) continue;
          const event = JSON.parse(line.slice(5)) as { t?: string; done?: boolean; error?: string };
          if (event.error) throw new Error(event.error);
          if (!event.t) continue;
          full += event.t;
          pending += event.t;
          setReply(full);
          for (;;) {   // phrases go to the voice as they finish: the first one early, the rest in longer, smoother pieces
            const match = SENTENCE.exec(pending);
            if (!match) break;
            const phrase = match[1];
            if (!started) { started = true; q.urls.push(voiceFor(phrase)); }   // the very first sentence starts the voice at once
            else { held = `${held} ${phrase}`.trim(); if (held.length >= 70) { q.urls.push(voiceFor(held)); held = ''; } }
            pending = pending.slice(match[0].length);
            pump();
          }
        }
      }
      if (held || pending.trim()) { q.urls.push(voiceFor(`${held} ${pending}`.trim())); pump(); }
      q.done = true;
      if (!full.trim()) throw new Error('empty');
      pump();
    } catch {
      if (controller.signal.aborted || !alive.current) return;
      q.done = true;
      if (!full.trim()) { setNotice(words.failed); setPhaseBoth('idle'); }
      else pump();
    }
  }, [pump, setPhaseBoth, stopSpeaking, voiceFor, words.failed]);

  const listen = useCallback(async () => {
    if (!alive.current) return;
    stopMic();
    if (!(await ensureMic()) || !alive.current || !stream.current || !analyser.current) { setPhaseBoth('idle'); return; }
    if (ctx.current?.state === 'suspended') await ctx.current.resume();
    setNotice(null);
    setPhaseBoth('listening');
    const chunks: Blob[] = [];
    const rec = new MediaRecorder(stream.current, MediaRecorder.isTypeSupported('audio/webm;codecs=opus') ? { mimeType: 'audio/webm;codecs=opus' } : undefined);
    recorder.current = rec;
    rec.ondataavailable = (event) => { if (event.data.size) chunks.push(event.data); };
    const buf = new Float32Array(analyser.current.fftSize);
    const begun = performance.now();
    let spoke = false;
    let above = 0;
    let quietSince = 0;
    let floor = 0.01;
    let calibrated = 0;
    let finished = false;
    rec.onstop = async () => {
      if (!alive.current || recorder.current !== rec) return;
      const blob = new Blob(chunks, { type: rec.mimeType || 'audio/webm' });
      if (!spoke) {
        if (silentRuns.current < 2 && alive.current) { silentRuns.current += 1; setTimeout(() => listenRef.current(), 200); } else setPhaseBoth('idle');
        return;
      }
      silentRuns.current = 0;
      setPhaseBoth('thinking');
      try {
        const result = await fetch(`${API_BASE_URL}/api/voice/transcribe`, { method: 'POST', headers: { ...authHeaders(), 'Content-Type': 'application/octet-stream' }, body: blob });
        if (!result.ok) throw new Error(String(result.status));
        const body = (await result.json()) as { text: string; language: 'ta' | 'en' };
        if (!alive.current) return;
        setLang(body.language);
        if (!body.text.trim()) { setTimeout(() => listenRef.current(), 100); return; }
        void answer(body.text.trim());
      } catch {
        setNotice(words.noSpeech);
        setPhaseBoth('idle');
      }
    };
    rec.start(250);
    const finish = () => { if (finished) return; finished = true; cancelAnimationFrame(loop.current); if (rec.state !== 'inactive') rec.stop(); level.current = 0; };
    const tick = () => {
      if (finished || !analyser.current) return;
      analyser.current.getFloatTimeDomainData(buf);
      let sum = 0;
      for (let i = 0; i < buf.length; i += 1) sum += buf[i] * buf[i];
      const rms = Math.sqrt(sum / buf.length);
      level.current = Math.min(1, rms * 9);
      const now = performance.now();
      if (now - begun < 400) { floor = Math.max(floor, rms); calibrated = now; }   // the room's own noise, measured at the start
      const threshold = Math.max(SPEECH_ON, floor * 2.6);
      if (rms > threshold) {
        above += 16;
        if (above >= START_MS) { spoke = true; quietSince = 0; }
      } else {
        above = 0;
        if (spoke) { if (!quietSince) quietSince = now; else if (now - quietSince >= END_MS) { finish(); return; } }
      }
      if ((!spoke && now - begun > NOBODY_MS) || now - begun > MAX_MS) { finish(); return; }
      void calibrated;
      loop.current = requestAnimationFrame(tick);
    };
    loop.current = requestAnimationFrame(tick);
    (rec as MediaRecorder & { finishNow?: () => void }).finishNow = finish;
  }, [answer, ensureMic, setPhaseBoth, stopMic, words.noSpeech]);
  listenRef.current = () => { void listen(); };

  useEffect(() => {
    alive.current = true;
    void apiRequest('/api/chat/voice/warm', { method: 'POST' }).catch(() => undefined);   // starts the fast Claude session while the screen opens
    void listen();
    return () => {
      alive.current = false;
      abort.current?.abort();
      stopMic();
      stopSpeaking();
      stream.current?.getTracks().forEach((track) => track.stop());
      void ctx.current?.close();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const tap = () => {
    if (phaseRef.current === 'speaking') { abort.current?.abort(); stopSpeaking(); void listen(); }
    else if (phaseRef.current === 'listening') (recorder.current as (MediaRecorder & { finishNow?: () => void }) | null)?.finishNow?.();
    else if (phaseRef.current === 'idle') { silentRuns.current = 0; void listen(); }
  };

  const caption = words[phase === 'error' ? 'idle' : phase];
  const hint = phase === 'speaking' ? words.tapInterrupt : phase === 'listening' ? words.tapDone : null;

  return (
    <div className="fixed inset-0 z-50 flex flex-col items-center bg-gradient-to-b from-white to-[#e8f4f6]" role="dialog" aria-label="Voice">
      <div className="flex w-full items-center justify-between px-5 pt-4">
        <button onClick={onClose} aria-label={words.end} className="flex h-10 w-10 items-center justify-center rounded-full border border-[#d8d6d3] bg-white text-lg text-[#605e5c] hover:bg-[#f3f2f1]">✕</button>
        <span className="text-[15px] font-semibold text-[#201f1e]">Neravai</span>
        <div role="radiogroup" aria-label="English voice" className="flex h-9 items-center rounded-full border border-[#d8d6d3] bg-white p-0.5 text-xs">
          {(['us', 'uk'] as const).map((id) => (
            <button key={id} role="radio" aria-checked={accent === id} onClick={() => pickAccent(id)}
              className={`h-full rounded-full px-3 font-semibold ${accent === id ? 'bg-[#20808D] text-white' : 'text-[#605e5c]'}`}>{id === 'us' ? 'US' : 'UK'}</button>
          ))}
        </div>
      </div>
      <div className="flex flex-1 flex-col items-center justify-center">
        <SandOrb phase={phase} level={level} size={Math.min(360, Math.round(window.innerWidth * 0.8))} onTap={tap} />
        <p className="mt-2 text-xl text-[#201f1e]">{caption}</p>
        <p className="mt-1 h-4 text-xs text-[#20808D]">{hint ?? ''}</p>
        {notice && <p className="mt-3 max-w-sm px-4 text-center text-sm text-[#a4262c]">{notice}</p>}
      </div>
      <div className="max-h-[32%] w-full max-w-2xl space-y-2 overflow-y-auto px-6 pb-3 text-center">
        {heard && <p className="text-base text-[#605e5c]">{heard}</p>}
        {reply && phase !== 'listening' && <p className="text-base leading-relaxed text-[#201f1e]">{reply}</p>}
      </div>
      <div className="pb-6">
        <button onClick={onClose} className="rounded-full bg-[#20808D] px-6 py-2.5 text-sm font-medium text-white hover:bg-[#1a6a75]">{words.end}</button>
      </div>
    </div>
  );
}
