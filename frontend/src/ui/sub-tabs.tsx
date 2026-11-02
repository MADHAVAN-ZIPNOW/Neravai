import { BUTTON_COLORS, type ButtonColor } from './button-colors';

interface Tab<T extends string> {
  id: T;
  label: string;
  color: ButtonColor;
  count?: number;
}

interface SubTabsProps<T extends string> {
  label: string;
  tabs: Tab<T>[];
  value: T;
  onChange: (id: T) => void;
}

/** Sub-pages inside a page: each tab is its own non-scrolling view. */
export function SubTabs<T extends string>({ label, tabs, value, onChange }: SubTabsProps<T>) {
  return (
    <div role="tablist" aria-label={label} className="flex shrink-0 flex-wrap gap-2">
      {tabs.map((tab) => {
        const active = tab.id === value;
        const colors = BUTTON_COLORS[tab.color];
        return (
          <button
            key={tab.id}
            type="button"
            role="tab"
            aria-selected={active}
            onClick={() => onChange(tab.id)}
            className={`min-h-11 rounded-lg px-4 text-sm font-semibold transition-colors ${active ? colors.active : colors.tinted}`}
          >
            {tab.label}
            {tab.count !== undefined && ` (${tab.count})`}
          </button>
        );
      })}
    </div>
  );
}
