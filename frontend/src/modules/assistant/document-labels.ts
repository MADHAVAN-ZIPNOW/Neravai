import type { Label } from '../ask/labels';

/** Text of the document upload strip, in English and Tamil. */
export const DOCS = {
  upload: { en: 'Upload a document to ask about', ta: 'கேள்வி கேட்க ஆவணத்தைப் பதிவேற்றுங்கள்' },
  limit: { en: 'Answer only from these documents', ta: 'இந்த ஆவணங்களிலிருந்து மட்டும் பதிலளி' },
  limitOff: { en: 'Searching all case documents too', ta: 'அனைத்து வழக்கு ஆவணங்களிலும் தேடுகிறது' },
  uploading: { en: 'Uploading', ta: 'பதிவேற்றுகிறது' },
  reading: { en: 'Reading the document…', ta: 'ஆவணத்தைப் படிக்கிறது…' },
  ready: { en: 'Ready to ask', ta: 'கேட்கத் தயார்' },
  remove: { en: 'Dismiss', ta: 'மூடு' },
  asked: { en: 'questions', ta: 'கேள்விகள்' },
  source: { en: 'Uploaded document', ta: 'பதிவேற்றிய ஆவணம்' },
  limits: { en: 'Accepted', ta: 'ஏற்கப்படுபவை' },
} satisfies Record<string, Label>;
