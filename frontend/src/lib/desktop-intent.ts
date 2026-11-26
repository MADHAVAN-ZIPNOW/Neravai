/**
 * Desktop app only: does this chat message ask to find a file or folder on the user's computer?
 * Such a message is answered by the local file search, not sent to Claude (which cannot see the PC).
 */
const VERB = /\b(find|search|look(?:ing)? for|locate|open|fetch|get|bring|show|take|pick|thedu|thedi|edu|eduthu)\b|தேடு|தேடி|எடு|கண்டுபிடி/i;
const THING = /\b(files?|folders?|documents?|docs?|pdfs?|docx|kopp?u|folder)\b|கோப்பு|ஃபோல்டர்|போல்டர்|ஆவணம்/i;
const PLACE = /\b(device|computer|laptop|pc|system|drive|desktop|local|my (files|folders|documents)|file ?name|named|called|namma|ennoda|en)\b|கணினி|சிஸ்டம்|என்(னு|னுடைய)/i;

export function asksForLocalFile(message: string): boolean {
  const text = message.trim();
  if (text.length < 6 || text.length > 300) return false;
  return VERB.test(text) && THING.test(text) && PLACE.test(text);
}
