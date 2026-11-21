import { getUiLanguage } from '../../hooks/ui-language';

/** Screen text in English and Tamil; only the language chosen (top bar or the composer switch) is shown. */
export interface Label {
  en: string;
  ta: string;
}

export const LABELS = {
  title: { en: 'Ask Documents', ta: 'ஆவணங்களிடம் கேள்' },
  hello: { en: 'Hello', ta: 'வணக்கம்' },
  intro: { en: 'Ask anything about your case documents. Answers come only from them, with exact quotes.',
    ta: 'உங்கள் வழக்கு ஆவணங்களைப் பற்றி எதையும் கேளுங்கள். பதில்கள் அவற்றிலிருந்து மட்டுமே, துல்லியமான மேற்கோள்களுடன்.' },
  status: { en: 'Answers from: your case documents only', ta: 'பதில்கள்: உங்கள் வழக்கு ஆவணங்களிலிருந்து மட்டும்' },
  connected: { en: 'connected', ta: 'இணைக்கப்பட்டது' },
  newChat: { en: '+ New chat', ta: '+ புதிய உரையாடல்' },
  placeholder: { en: 'Ask about your case documents…', ta: 'உங்கள் வழக்கு ஆவணங்களைப் பற்றி கேளுங்கள்…' },
  send: { en: 'Send', ta: 'அனுப்பு' },
  hint: { en: 'Enter to send · Shift+Enter for a new line', ta: 'அனுப்ப Enter · புதிய வரிக்கு Shift+Enter' },
  listening: { en: 'Listening… speak now', ta: 'கேட்கிறது… இப்போது பேசுங்கள்' },
  speak: { en: 'Speak your question', ta: 'உங்கள் கேள்வியைப் பேசுங்கள்' },
  stopSpeaking: { en: 'Stop voice input', ta: 'குரல் உள்ளீட்டை நிறுத்து' },
  model: { en: 'Model', ta: 'மாதிரி' },
  stageSearch: { en: 'Searching your documents…', ta: 'உங்கள் ஆவணங்களைத் தேடுகிறது…' },
  stageRead: { en: 'Reading the passages found…', ta: 'கண்டறிந்த பகுதிகளைப் படிக்கிறது…' },
  stageCheck: { en: 'Checking every quote against the documents…', ta: 'ஒவ்வொரு மேற்கோளையும் சரிபார்க்கிறது…' },
  stageWrite: { en: 'Writing the answer…', ta: 'பதிலை எழுதுகிறது…' },
  noAnswer: { en: 'No answer given', ta: 'பதில் வழங்கப்படவில்லை' },
  sources: { en: 'Sources', ta: 'ஆதாரங்கள்' },
  noSources: { en: 'No sources: nothing was stated.', ta: 'ஆதாரங்கள் இல்லை: எதுவும் கூறப்படவில்லை.' },
  page: { en: 'Page', ta: 'பக்கம்' },
  document: { en: 'Document', ta: 'ஆவணம்' },
  confidence: { en: 'Confidence', ta: 'நம்பகத்தன்மை' },
  partial: { en: 'Answers only part of the question', ta: 'கேள்வியின் ஒரு பகுதிக்கு மட்டுமே பதில்' },
  conflicting: { en: 'The sources disagree', ta: 'ஆதாரங்கள் முரண்படுகின்றன' },
  copy: { en: 'Copy', ta: 'நகலெடு' },
  copied: { en: '✓ Copied', ta: '✓ நகலெடுக்கப்பட்டது' },
  checkNote: { en: 'Built only from checked quotes. Verify before relying on it.', ta: 'சரிபார்த்த மேற்கோள்களிலிருந்து மட்டுமே. பயன்படுத்தும் முன் சரிபார்க்கவும்.' },
  question: { en: 'Question', ta: 'கேள்வி' },
  of: { en: 'of', ta: '/' },
  retry: { en: 'Try again', ta: 'மீண்டும் முயலவும்' },
  notEnabled: { en: 'Document answers are switched off on this server.', ta: 'இந்த சேவையகத்தில் ஆவண பதில்கள் அணைக்கப்பட்டுள்ளன.' },
  attach: { en: 'Add a file (its text goes into the message)', ta: 'கோப்பைச் சேர் (அதன் உரை செய்தியில் சேரும்)' },
  attached: { en: 'added to the message.', ta: 'செய்தியில் சேர்க்கப்பட்டது.' },
  attachCut: { en: 'only the first part was added.', ta: 'முதல் பகுதி மட்டும் சேர்க்கப்பட்டது.' },
  reading: { en: 'Reading the file…', ta: 'கோப்பைப் படிக்கிறது…' },
  failed: { en: 'The question could not be answered', ta: 'கேள்விக்கு பதிலளிக்க முடியவில்லை' },
};

export const SUGGESTIONS: { icon: string; title: Label; text: Label }[] = [
  { icon: '📅', title: { en: 'Key dates', ta: 'முக்கிய தேதிகள்' },
    text: { en: 'When was the notice sent to the respondent?', ta: 'எதிர்மனுதாரருக்கு அறிவிப்பு எப்போது அனுப்பப்பட்டது?' } },
  { icon: '⚖️', title: { en: 'Relief sought', ta: 'கோரப்பட்ட நிவாரணம்' },
    text: { en: 'What relief does the petitioner seek?', ta: 'மனுதாரர் என்ன நிவாரணம் கோருகிறார்?' } },
  { icon: '👥', title: { en: 'Parties', ta: 'தரப்பினர்' },
    text: { en: 'Who is the respondent in the writ petition?', ta: 'இந்த ரிட் மனுவில் எதிர்மனுதாரர் யார்?' } },
  { icon: '📋', title: { en: 'Property details', ta: 'சொத்து விவரங்கள்' },
    text: { en: 'What is the extent of the property in the schedule?', ta: 'அட்டவணையில் உள்ள சொத்தின் பரப்பு என்ன?' } },
];

export function text(label: Label): string {
  return getUiLanguage() === 'ta' ? label.ta : label.en;
}
