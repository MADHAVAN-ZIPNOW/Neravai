export type OrbState = 'idle' | 'listening' | 'thinking' | 'speaking' | 'muted';

/** The big animated circle of the voice mode: it breathes while listening, pulses while thinking and ripples while the AI speaks. */
export function VoiceOrb({ state }: { state: OrbState }) {
  const tone = state === 'muted' ? 'from-[#c8c6c4] to-[#8a8886]' : state === 'speaking' ? 'from-[#8ecbff] to-[#0078d4]' : 'from-[#a5d4ff] to-[#106ebe]';
  return (
    <div className="relative flex h-56 w-56 shrink-0 items-center justify-center" aria-hidden>
      {(state === 'listening' || state === 'speaking') && (
        <>
          <span className="voice-ring absolute inset-0 rounded-full bg-[#0078d4]/20" />
          <span className="voice-ring absolute inset-0 rounded-full bg-[#0078d4]/15 [animation-delay:.6s]" />
        </>
      )}
      <span className={`voice-orb voice-orb-${state} relative h-40 w-40 rounded-full bg-gradient-to-br shadow-[0_8px_40px_rgba(0,120,212,.35)] ${tone}`} />
    </div>
  );
}
