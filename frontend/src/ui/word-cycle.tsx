import { useEffect, useState } from 'react';

const WORDS = ['Justice', 'நீதி', 'न्याय'];
const LINES = [
  'Supreme Court of India: the final guardian of the Constitution.',
  'Article 14: equality before the law.',
  'Article 21: protection of life and personal liberty.',
  'Draft petitions faster. Review them with care.',
];
const WORD_MS = 2200;
const LINE_MS = 4400;

function useCycle(length: number, ms: number): number {
  const [index, setIndex] = useState(0);
  useEffect(() => {
    const timer = window.setInterval(() => setIndex((i) => (i + 1) % length), ms);
    return () => window.clearInterval(timer);
  }, [length, ms]);
  return index;
}

/** A big word and a short line that change every few seconds, each fading up into place. */
export function WordCycle() {
  const word = WORDS[useCycle(WORDS.length, WORD_MS)];
  const line = LINES[useCycle(LINES.length, LINE_MS)];
  return (
    <div className="text-center">
      <style>{'@keyframes cycleIn{from{opacity:0;transform:translateY(10px)}to{opacity:1;transform:none}}'}</style>
      <p key={word} className="min-h-[3rem] text-4xl font-semibold" style={{ animation: 'cycleIn 0.7s ease both' }}>{word}</p>
      <p key={line} className="mx-auto mt-3 min-h-[3rem] max-w-sm text-sm leading-6 text-slate-300" style={{ animation: 'cycleIn 0.7s ease both' }}>{line}</p>
    </div>
  );
}
