import { useEffect, useState } from 'react';

/** The microphone's live loudness (0 to 1) and the name of the device in use, so the screen can show that the sound is arriving. */
export function useMicLevel(active: boolean) {
  const [level, setLevel] = useState(0);
  const [device, setDevice] = useState<string | null>(null);

  useEffect(() => {
    if (!active || !navigator.mediaDevices?.getUserMedia) return undefined;
    let stopped = false;
    let frame = 0;
    let stream: MediaStream | null = null;
    let context: AudioContext | null = null;

    navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } }).then((opened) => {
      if (stopped) { opened.getTracks().forEach((track) => track.stop()); return; }
      stream = opened;
      setDevice(opened.getAudioTracks()[0]?.label || null);
      context = new AudioContext();
      const analyser = context.createAnalyser();
      analyser.fftSize = 512;
      context.createMediaStreamSource(opened).connect(analyser);
      const samples = new Uint8Array(analyser.fftSize);
      const tick = () => {
        analyser.getByteTimeDomainData(samples);
        let peak = 0;
        for (const sample of samples) peak = Math.max(peak, Math.abs(sample - 128));
        setLevel(Math.min(1, peak / 64));
        frame = requestAnimationFrame(tick);
      };
      tick();
    }).catch(() => { /* the permission hook already explains a blocked microphone */ });

    return () => {
      stopped = true;
      cancelAnimationFrame(frame);
      stream?.getTracks().forEach((track) => track.stop());
      void context?.close();
      setLevel(0);
    };
  }, [active]);

  return { level, device };
}
