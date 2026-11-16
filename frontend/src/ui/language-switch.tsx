import { setUiLanguage, useUiLanguage } from '../hooks/ui-language';

/** English / Tamil choice for the whole screen. */
export function LanguageSwitch() {
  const language = useUiLanguage();
  return (
    <label className="flex items-center gap-2 text-sm text-slate-700">
      <span className="sr-only">Language</span>
      <select
        value={language}
        onChange={(event) => setUiLanguage(event.target.value === 'ta' ? 'ta' : 'en')}
        className="min-h-11 rounded-md border border-slate-300 bg-white px-2 font-medium"
      >
        <option value="en">English</option>
        <option value="ta">தமிழ்</option>
      </select>
    </label>
  );
}
