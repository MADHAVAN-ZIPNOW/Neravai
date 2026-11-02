export type ButtonColor = 'blue' | 'emerald' | 'violet' | 'orange' | 'rose' | 'cyan' | 'indigo' | 'fuchsia';

/** Active = filled, others = tinted. Full class strings so Tailwind can see them. */
export const BUTTON_COLORS: Record<ButtonColor, { active: string; tinted: string }> = {
  blue: { active: 'bg-blue-700 text-white shadow-md', tinted: 'bg-blue-100 text-blue-900 hover:bg-blue-200' },
  emerald: { active: 'bg-emerald-700 text-white shadow-md', tinted: 'bg-emerald-100 text-emerald-900 hover:bg-emerald-200' },
  violet: { active: 'bg-violet-700 text-white shadow-md', tinted: 'bg-violet-100 text-violet-900 hover:bg-violet-200' },
  orange: { active: 'bg-orange-700 text-white shadow-md', tinted: 'bg-orange-100 text-orange-900 hover:bg-orange-200' },
  rose: { active: 'bg-rose-700 text-white shadow-md', tinted: 'bg-rose-100 text-rose-900 hover:bg-rose-200' },
  cyan: { active: 'bg-cyan-700 text-white shadow-md', tinted: 'bg-cyan-100 text-cyan-900 hover:bg-cyan-200' },
  indigo: { active: 'bg-indigo-700 text-white shadow-md', tinted: 'bg-indigo-100 text-indigo-900 hover:bg-indigo-200' },
  fuchsia: { active: 'bg-fuchsia-700 text-white shadow-md', tinted: 'bg-fuchsia-100 text-fuchsia-900 hover:bg-fuchsia-200' },
};
