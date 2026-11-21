import type { Label } from '../ask/labels';

/** Text of the single Lawyer AI chat (both modes), in English and Tamil. */
export const CHAT = {
  title: { en: 'Lawyer AI Chat', ta: 'லாயர் AI உரையாடல்' },
  draft: { en: 'Draft petition', ta: 'மனு வரைவு' },
  ask: { en: 'Ask documents', ta: 'ஆவணங்களிடம் கேள்' },
  newChat: { en: '+ New chat', ta: '+ புதிய உரையாடல்' },
  chats: { en: 'Chats', ta: 'உரையாடல்கள்' },
  noChats: { en: 'No chats yet', ta: 'உரையாடல்கள் இல்லை' },
  claude: { en: 'Claude', ta: 'Claude' },
  account: { en: 'Lawyer AI account', ta: 'Lawyer AI கணக்கு' },
  connected: { en: 'connected', ta: 'இணைக்கப்பட்டது' },
  notConnected: { en: 'not connected', ta: 'இணைக்கப்படவில்லை' },
  noTemplate: { en: 'No template yet', ta: 'வார்ப்புரு இல்லை' },
  editCase: { en: 'Edit case details', ta: 'வழக்கு விவரங்களைத் திருத்து' },
  draftIntro: { en: 'Tell me the case facts in Tamil or English. I will pick the right petition, ask for what is missing and draft it.',
    ta: 'வழக்கு விவரங்களை தமிழ் அல்லது ஆங்கிலத்தில் சொல்லுங்கள். சரியான மனுவைத் தேர்ந்தெடுத்து, விடுபட்டதைக் கேட்டு, வரைவேன்.' },
  draftPlaceholder: { en: 'Type the case facts in Tamil or English…', ta: 'வழக்கு விவரங்களை தமிழ் அல்லது ஆங்கிலத்தில் தட்டச்சு செய்யுங்கள்…' },
  generate: { en: 'Generate petition', ta: 'மனுவை உருவாக்கு' },
  ready: { en: 'All required details are collected.', ta: 'தேவையான அனைத்து விவரங்களும் சேகரிக்கப்பட்டன.' },
  dismiss: { en: 'Dismiss', ta: 'மூடு' },
  working: { en: 'Claude is reading the facts…', ta: 'Claude விவரங்களைப் படிக்கிறது…' },
};

export const DRAFT_SUGGESTIONS: { icon: string; title: Label; text: Label }[] = [
  { icon: '💍', title: { en: 'Divorce petition', ta: 'விவாகரத்து மனு' },
    text: { en: 'I need a divorce petition in the Family Court, Chennai.', ta: 'சென்னை குடும்ப நல நீதிமன்றத்தில் விவாகரத்து மனு வேண்டும்.' } },
  { icon: '🔓', title: { en: 'Anticipatory bail', ta: 'முன்ஜாமீன்' },
    text: { en: 'I need an anticipatory bail petition in the Madras High Court.', ta: 'சென்னை உயர் நீதிமன்றத்தில் முன்ஜாமீன் மனு வேண்டும்.' } },
  { icon: '⚖️', title: { en: 'Regular bail', ta: 'ஜாமீன்' },
    text: { en: 'I need a bail petition before the Magistrate court.', ta: 'நடுவர் நீதிமன்றத்தில் ஜாமீன் மனு வேண்டும்.' } },
  { icon: '📝', title: { en: 'Something else', ta: 'வேறு மனு' },
    text: { en: 'Help me choose the right petition for my client.', ta: 'என் கட்சிக்காரருக்கு சரியான மனுவைத் தேர்ந்தெடுக்க உதவுங்கள்.' } },
];
