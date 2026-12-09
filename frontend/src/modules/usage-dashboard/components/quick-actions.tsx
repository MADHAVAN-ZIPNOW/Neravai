import { Link } from 'react-router-dom';

const ACTIONS = [
  { to: '/assistant', label: 'Ask a Question', icon: '💬', color: 'bg-[#0f6cbd]' },
  { to: '/upload', label: 'Upload Document', icon: '⬆️', color: 'bg-[#7b4fb8]' },
  { to: '/documents', label: 'Manage Documents', icon: '📚', color: 'bg-[#107c10]' },
  { to: '/assistant/petitions', label: 'Generated Petitions', icon: '📄', color: 'bg-[#ca5010]' },
];

export function QuickActions() {
  return (
    <div className="space-y-2">
      {ACTIONS.map((a) => (
        <Link key={a.to} to={a.to} className={`flex items-center justify-between rounded-md px-3 py-2.5 text-sm font-medium text-white hover:opacity-90 ${a.color}`}>
          <span className="flex items-center gap-2"><span aria-hidden="true">{a.icon}</span>{a.label}</span>
          <span aria-hidden="true">→</span>
        </Link>
      ))}
    </div>
  );
}
