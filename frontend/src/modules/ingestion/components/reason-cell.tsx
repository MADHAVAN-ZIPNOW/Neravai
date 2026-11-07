interface ReasonText {
  why: string;
  action: string;
}

const REASONS: { startsWith: string; text: ReasonText }[] = [
  {
    startsWith: 'OCR produced no readable text',
    text: { why: 'OCR found no text on this page.', action: 'Open the page: if it is blank or only a picture, press Reject. If it has text, press Re-OCR at 600 dpi.' },
  },
  {
    startsWith: 'BLANK_PAGE',
    text: { why: 'The page is blank.', action: 'Nothing to read, so it was skipped. No action needed.' },
  },
  {
    startsWith: 'Table could not be read',
    text: { why: 'A table on this page could not be read with confidence.', action: 'Compare with the original. If the table text is right press Approve & Index, otherwise Re-OCR.' },
  },
  {
    startsWith: 'OCR confidence',
    text: { why: 'The scan is hard to read (low OCR confidence).', action: 'Press Re-OCR at 600 dpi. If the text is right after that, Approve & Index.' },
  },
  {
    startsWith: 'TEXT_QUALITY',
    text: { why: 'The extracted text is unreadable (garbled letters).', action: 'Press Re-OCR. If it stays garbled, Reject.' },
  },
  {
    startsWith: 'ID_DOCUMENT',
    text: { why: 'The page looks like an identity card (PAN, Aadhaar, licence, voter ID or passport).', action: 'Kept out on purpose. Press Reject unless it must be searchable.' },
  },
  {
    startsWith: 'PHOTO_PAGE',
    text: { why: 'The page is only a picture.', action: 'It was sent to the Images tab. Say OK or Not OK there.' },
  },
];

export function explainReason(reason: string | null): ReasonText | null {
  if (!reason) return null;
  const found = REASONS.find((item) => reason.startsWith(item.startsWith));
  return found?.text ?? { why: reason, action: 'Open the page and decide.' };
}

/** The reason a page was held, in plain words, with what to do about it. Wraps instead of being cut off. */
export function ReasonCell({ reason }: { reason: string | null }) {
  const text = explainReason(reason);
  if (!text) return <span>—</span>;
  return (
    <span className="block whitespace-normal break-words text-sm" title={reason ?? undefined}>
      <span className="block font-medium text-slate-900">{text.why}</span>
      <span className="block text-xs text-slate-600">{text.action}</span>
    </span>
  );
}
