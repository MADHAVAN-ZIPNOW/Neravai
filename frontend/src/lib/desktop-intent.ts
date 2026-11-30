/**
 * Desktop app only: does this chat message ask to find a file or folder on the user's computer?
 * Such a message is answered by the local file search, not sent to Claude (which cannot see the PC).
 */
const VERB = /\b(find|search|look(?:ing)? for|locate|open|fetch|get|bring|show|take|pick|thedu|thedi|edu|eduthu)\b|தேடு|தேடி|எடு|கண்டுபிடி/i;
const THING = /\b(files?|folders?|documents?|docs?|pdfs?|docx|kopp?u|folder)\b|கோப்பு|ஃபோல்டர்|போல்டர்|ஆவணம்|ஃபைல்|பைல்/i;
const PLACE = /\b(device|computer|laptop|pc|system|drive|desktop|local|my (files|folders|documents)|file ?name|named|called|namma|ennoda|en|explor\w*)\b|கணினி|சிஸ்டம்|என்(னு|னுடைய)/i;

/** The user says they do not know where a file is, or that it is missing. */
const WHEREABOUTS = /\b(where|enga|engae|irukku|theriyala|theriyadhu|kidaikkala|lost|misplaced|can'?t find|cannot find|unable to find)\b|எங்கே|எங்க|தெரியல|கிடைக்கல/i;

/** "where ... file" or "file ... where" close together: the user is asking where a file is (not asking the documents about a place). */
const WHERE_FILE = new RegExp('\\bwhere\\s+(is|are|was)\\s+(my|the|that|this|our)?\\s*([^.?!]{0,40}?)\\b(files?|folders?|documents?|docs?|pdfs?)' + '|' + '\\bwhere\\s+(my|the|our)\\s+(\\w+\\s+){0,4}(?:files?|folders?|documents?|docs?|pdfs?)\\s+(is|are)\\b' + '|' + '\\b(?:files?|folders?|documents?|docs?|pdfs?)\\b[^.?!]{0,50}\\bwhere\\s+(it|they|that|this)\\s+(is|are)\\b', 'i');
/** Says a file cannot be found or is lost. */
const LOST = /\b(can'?t find|cannot find|unable to find|lost|misplaced|theriyala|theriyadhu|kidaikkala)\b|தெரியல|கிடைக்கல/i;

/** "check / review / open the folder named X", "I will give you the name of the folder": a work verb plus a file or folder given by name (no "find" or "my computer" needed). */
const ACTION = /\b(check|review|read|open|see|view|go through|scan|analy[sz]e|summari[sz]e|look (at|into|inside|in))\b/i;
const NAMED_ITEM = /\b(name\s+(of|o|is)\s+(the\s+|my\s+)?(files?|folders?)|(files?|folders?)\s+(name|named|called)|(the|my)\s+(files?|folders?)\s+(name|named|called))\b/i;

/** The user asks to search the web / look something up online (answered by Claude with the allowed legal sites, after the user's permission). */
const WEB_SEARCH = /\b(web ?search|search (the |on the |in the )?(web|internet|net|online)|search online|(do|use|make) (a |the )?(web|online|internet) search|look ?(it |this |that )?up (online|on the (web|internet|net))|look up|google (it|this|that)|browse (the )?(web|internet)|find (it |this |that )?(online|on the (web|internet|net))|online (la|il) (thedu|thedi)|web (la|il) (thedu|thedi))\b|இணையத்தில்|வலையில்/i;

export function asksForWebSearch(message: string): boolean {
  const text = message.trim();
  return text.length >= 6 && text.length <= 600 && WEB_SEARCH.test(text);
}

export function asksForLocalFile(message: string): boolean {
  const text = message.trim();
  if (text.length < 6 || text.length > 300) return false;
  if (!THING.test(text)) return false;
  if (WHERE_FILE.test(text) || LOST.test(text)) return true;  // "I don't know where my file is, check and tell me": no verb needed
  if (ACTION.test(text) && NAMED_ITEM.test(text)) return true;
  return VERB.test(text) && (PLACE.test(text) || WHEREABOUTS.test(text));
}
