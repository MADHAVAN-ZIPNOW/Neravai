import { toggleTheme, useTheme } from '../hooks/theme';

/** Sun / moon button in the top bar: switches between the white and the dark look. */
export function ThemeToggle() {
  const theme = useTheme();
  return (
    <button type="button" onClick={toggleTheme} aria-label={theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'} title={theme === 'dark' ? 'Light mode' : 'Dark mode'}
      className="flex h-8 w-8 items-center justify-center rounded-full text-base text-[#605e5c] hover:bg-[#f3f2f1]">
      {theme === 'dark' ? '☀️' : '🌙'}
    </button>
  );
}
