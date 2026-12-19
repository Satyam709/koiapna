export const messages = {
  en: {
    brand: 'Garmahat', tag: 'Community care', title: 'Share warmth tonight.',
    intro: 'Connect spare blankets and fresh meals with people who need them.',
    status: 'Service status', loading: 'Connecting…', ready: 'Connected',
    error: 'Unable to connect', retry: 'Try again', mock: 'Demo data',
    missing: 'Page not found', home: 'Back home',
  },
  hi: {
    brand: 'गरमाहट', tag: 'सामुदायिक सेवा', title: 'आज रात गरमाहट बाँटें।',
    intro: 'अतिरिक्त कंबल और ताज़ा भोजन ज़रूरतमंद लोगों तक पहुँचाएँ।',
    status: 'सेवा की स्थिति', loading: 'जुड़ रहे हैं…', ready: 'सेवा उपलब्ध है',
    error: 'संपर्क नहीं हो पाया', retry: 'फिर कोशिश करें', mock: 'डेमो डेटा',
    missing: 'पेज नहीं मिला', home: 'होम पर जाएँ',
  },
}
export type Language = keyof typeof messages
export type Copy = typeof messages.en
