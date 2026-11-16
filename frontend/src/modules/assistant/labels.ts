import { getUiLanguage } from '../../hooks/ui-language';

/** Screen text in English and Tamil; only the language chosen in the top bar is shown. */
interface Label {
  en: string;
  ta: string;
}

export const LABELS = {
  sessions: { en: 'Sessions', ta: 'அமர்வுகள்' },
  petitionType: { en: 'Petition type', ta: 'மனு வகை' },
  jurisdiction: { en: 'Jurisdiction', ta: 'அதிகார எல்லை' },
  language: { en: 'Language', ta: 'மொழி' },
  missing: { en: 'missing', ta: 'இல்லை' },
  giveDetails: { en: 'Give the petition type, state and language.', ta: 'மனு வகை, மாநிலம் மற்றும் மொழியைத் தரவும்.' },
  moreDetails: { en: 'court city, counsel details, court fee, documents…', ta: 'நீதிமன்ற நகரம், வழக்கறிஞர் விவரங்கள், நீதிமன்றக் கட்டணம், ஆவணங்கள்…' },
  chats: { en: 'Chats', ta: 'உரையாடல்கள்' },
  newChat: { en: 'New chat', ta: 'புதிய உரையாடல்' },
  generate: { en: 'Generate petition', ta: 'மனுவை உருவாக்கு' },
  download: { en: 'Download DOCX', ta: 'DOCX பதிவிறக்கு' },
  downloadPdf: { en: 'Download PDF', ta: 'PDF பதிவிறக்கு' },
  preparingFile: { en: 'Preparing the file…', ta: 'கோப்பைத் தயார் செய்கிறது…' },
  clearChat: { en: 'Clear chat', ta: 'உரையாடலை அழி' },
  editCase: { en: 'Edit case details', ta: 'வழக்கு விவரங்களைத் திருத்து' },
  caseDetails: { en: 'Case details', ta: 'வழக்கு விவரங்கள்' },
  checklist: { en: 'Required details', ta: 'தேவையான விவரங்கள்' },
  missingDetails: { en: 'Missing details', ta: 'தவறாக விடப்பட்ட விவரங்கள்' },
  allChatDone: { en: 'All details for the chat are collected.', ta: 'அரட்டையில் தேவையான விவரங்கள் அனைத்தும் சேகரிக்கப்பட்டன.' },
  template: { en: 'Template', ta: 'வார்ப்புரு' },
  noTemplate: { en: 'No template selected yet', ta: 'இன்னும் வார்ப்புரு தேர்ந்தெடுக்கப்படவில்லை' },
  chooseTemplate: { en: 'Choose a template', ta: 'வார்ப்புருவைத் தேர்ந்தெடுக்கவும்' },
  useTemplate: { en: 'Use', ta: 'பயன்படுத்து' },
  changeTemplate: { en: 'Change template (same details)', ta: 'வேறு வார்ப்புரு (அதே விவரங்கள்)' },
  placeholder: { en: 'Type the case facts in Tamil or English…', ta: 'வழக்கு விவரங்களை தமிழ் அல்லது ஆங்கிலத்தில் தட்டச்சு செய்யுங்கள்…' },
  send: { en: 'Send', ta: 'அனுப்பு' },
  advanced: { en: 'Advanced', ta: 'மேம்பட்டது' },
  save: { en: 'Save changes', ta: 'மாற்றங்களைச் சேமி' },
  cancel: { en: 'Cancel', ta: 'ரத்து' },
  openMessage: { en: 'Open', ta: 'திற' },
  emptyChat: { en: 'Start by typing the case facts.', ta: 'வழக்கு விவரங்களைத் தட்டச்சு செய்து தொடங்குங்கள்.' },
  generatePrompt: { en: 'All required details are collected. Generate petition?', ta: 'தேவையான அனைத்து விவரங்களும் சேகரிக்கப்பட்டன. மனுவை உருவாக்கலாமா?' },
  draftTemplate: { en: 'Draft template (development only)', ta: 'வரைவு வார்ப்புரு (மேம்பாட்டுக்கு மட்டும்)' },
  modelReady: { en: 'Model ready', ta: 'மாடல் தயார்' },
  modelChecking: { en: 'Checking the model…', ta: 'மாடலைச் சரிபார்க்கிறது…' },
  modelThinking: { en: 'Thinking…', ta: 'யோசிக்கிறது…' },
  modelOffline: { en: 'Model not available', ta: 'மாடல் கிடைக்கவில்லை' },
  modelMissing: { en: 'Model not installed', ta: 'மாடல் நிறுவப்படவில்லை' },
  yes: { en: 'Yes', ta: 'ஆம்' },
  no: { en: 'No', ta: 'இல்லை' },
  notSet: { en: 'Not set', ta: 'குறிப்பிடப்படவில்லை' },
} satisfies Record<string, Label>;

/** The label in the chosen language. */
export function text(label: Label): string {
  return label[getUiLanguage()];
}

export const CHAT_ROW_HEIGHT = 64;
export const CHECK_ROW_HEIGHT = 52;
export const OPTION_ROW_HEIGHT = 92;
export const FIELDS_PER_PAGE = 4;
