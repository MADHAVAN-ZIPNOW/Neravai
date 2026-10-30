interface ActionNoticeProps {
  notice: { tone: 'good' | 'bad'; text: string } | null;
  onDismiss: () => void;
}

export function ActionNotice({ notice, onDismiss }: ActionNoticeProps) {
  if (!notice) return null;
  const tone = notice.tone === 'good' ? 'border-green-200 bg-green-50 text-green-800' : 'border-red-200 bg-red-50 text-red-800';
  return (
    <div role="status" className={`mb-4 flex items-start justify-between gap-3 rounded-md border p-3 text-sm ${tone}`}>
      <span className="break-words">{notice.text}</span>
      <button type="button" onClick={onDismiss} className="min-h-11 shrink-0 px-2 font-medium underline">
        Dismiss
      </button>
    </div>
  );
}
