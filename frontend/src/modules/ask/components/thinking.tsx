import { useEffect, useState } from 'react';
import { LABELS, text } from '../labels';
import { WorkingMark } from '../../../ui/ms-logo';

const STAGES = [LABELS.stageSearch, LABELS.stageRead, LABELS.stageCheck, LABELS.stageWrite];
const SECONDS_PER_STAGE = 3;

/** "Working" steps while the server searches, reads, checks quotes and writes. The steps are paced by time, not reported by the server. */
export function Thinking() {
  const [started] = useState(() => Date.now());
  const [now, setNow] = useState(started);
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);
  const seconds = Math.floor((now - started) / 1000);
  const current = Math.min(Math.floor(seconds / SECONDS_PER_STAGE), STAGES.length - 1);

  return (
    <div className="flex gap-3" role="status">
      <span className="flex h-8 w-8 items-center justify-center"><WorkingMark /></span>
      <div className="min-w-0 flex-1">
        <ul className="space-y-1 text-sm">
          {STAGES.slice(0, current + 1).map((stage, index) => (
            <li key={stage.en} className={index === current ? 'font-medium text-[#201f1e]' : 'text-[#605e5c]'}>
              <span className="mr-2 inline-block w-3 text-center">{index === current ? '›' : '✓'}</span>
              {text(stage)}
              {index === current && <span className="ml-2 text-xs font-normal text-[#a19f9d]">{seconds}s</span>}
            </li>
          ))}
        </ul>
        <div className="fluent-bar mt-3 h-[3px] w-full max-w-xs overflow-hidden rounded-full bg-[#edebe9]" aria-hidden />
      </div>
    </div>
  );
}
