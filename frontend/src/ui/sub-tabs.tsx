import { ICON_TILE, type ButtonColor } from './button-colors';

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

/** Sub-pages inside a page, as a Fluent segmented switch: grey track, the selected tab a white chip (like the language switch). */
export function SubTabs<T extends string>({ label, tabs, value, onChange }: SubTabsProps<T>) {
  return (
    <div role="tablist" aria-label={label} className="inline-flex shrink-0 flex-wrap gap-0.5 self-start rounded-lg bg-[#f3f2f1] p-1">
      {tabs.map((tab) => {
        const active = tab.id === value;
        return (
          <button
            key={tab.id}
            type="button"
            role="tab"
            aria-selected={active}
            onClick={() => onChange(tab.id)}
            className={`inline-flex min-h-9 items-center gap-2 rounded-md px-3 text-sm transition-colors ${
              active ? 'bg-white font-semibold text-[#0f6cbd] shadow-sm' : 'font-medium text-[#424242] hover:text-[#242424]'}`}
          >
            <span aria-hidden className={`h-2 w-2 rounded-full ${ICON_TILE[tab.color]}`} />
            {tab.label}
            {tab.count !== undefined && (
              <span className={`rounded-full px-1.5 text-xs ${active ? 'bg-[#ebf3fc] text-[#0f6cbd]' : 'bg-white text-[#616161]'}`}>{tab.count}</span>
            )}
          </button>
        );
      })}
    </div>
  );
}
