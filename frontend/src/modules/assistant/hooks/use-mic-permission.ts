import { useCallback, useEffect, useState } from 'react';

/**
 * 'checking' until the browser has answered; 'denied' = blocked by the user; 'nomic' = no microphone; 'busy' = another app holds it;
 * 'insecure' = the page is not https or localhost (browsers refuse the microphone there).
 */
export type MicStatus = 'checking' | 'granted' | 'denied' | 'nomic' | 'busy' | 'insecure';

/** Asks the browser for the microphone (it shows its Allow/Block prompt) and keeps the answer up to date if the user changes it later. */
export function useMicPermission() {
  const [status, setStatus] = useState<MicStatus>('checking');

  const request = useCallback(async () => {
    if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
      setStatus('insecure');
      return false;
    }
    setStatus('checking');
    try {
      // Echo cancellation and noise suppression matter once the AI speaks aloud: the mic must not hear the AI's own voice.
      const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
      stream.getTracks().forEach((track) => track.stop()); // only the permission is wanted here; speech recognition opens its own stream
      setStatus('granted');
      return true;
    } catch (caught) {
      const name = caught instanceof DOMException ? caught.name : '';
      setStatus(name === 'NotFoundError' || name === 'OverconstrainedError' ? 'nomic' : name === 'NotReadableError' || name === 'AbortError' ? 'busy' : 'denied');
      return false;
    }
  }, []);

  // Follow the browser's setting: the user may block or allow the microphone from the address bar while the page is open.
  useEffect(() => {
    let watched: PermissionStatus | null = null;
    const sync = () => {
      if (watched?.state === 'denied') setStatus('denied');
      else if (watched?.state === 'granted') setStatus((current) => (current === 'denied' ? 'checking' : current));
    };
    navigator.permissions?.query({ name: 'microphone' as PermissionName }).then((result) => {
      watched = result;
      result.addEventListener('change', sync);
    }).catch(() => { /* Safari/Firefox cannot be queried: the getUserMedia answer is used instead */ });
    return () => watched?.removeEventListener('change', sync);
  }, []);

  return { status, request };
}
