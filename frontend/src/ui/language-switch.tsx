import { setUiLanguage, useUiLanguage, type UiLanguage } from '../hooks/ui-language';

const OPTIONS: { id: UiLanguage; label: string; title: string }[] = [
  { id: 'en', label: 'EN', title: 'English' },
  { id: 'ta', label: 'தமிழ்', title: 'Tamil' },
];

/** English / Tamil for the whole screen (and the voice input): one Fluent segmented pill in the top bar. */
export function LanguageSwitch() {
  const language = useUiLanguage();
  return (
    <div role="radiogroup" aria-label="Language" className="flex h-8 items-center rounded-full bg-[#f3f2f1] p-0.5 text-[13px]">
      {OPTIONS.map((option) => (
        <button
          key={option.id}
          type="button"
          role="radio"
          aria-checked={language === option.id}
          title={option.title}
          onClick={() => setUiLanguage(option.id)}
          className={`h-full rounded-full px-3 font-medium transition ${
            language === option.id ? 'bg-white text-[#0f6cbd] shadow-sm' : 'text-[#605e5c] hover:text-[#201f1e]'}`}
        >
          {option.label}
        </button>
      ))}
    </div>
  );
}
