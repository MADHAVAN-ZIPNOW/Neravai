import { describe, expect, it } from 'vitest';
import { asksForLocalFile, asksForWebSearch } from './desktop-intent';

describe('asksForWebSearch', () => {
  it.each([
    'i dont have diveroce case petition so do the web search and give ne some petition',
    'search online for a divorce petition format',
    'please look up the Section 125 CrPC judgment',
    'Search the web for Madras High Court bail orders',
  ])('is a web search request: %s', (message) => expect(asksForWebSearch(message)).toBe(true));
  it.each(['draft a divorce petition', 'hello', 'summarise the uploaded judgment'])('is not: %s', (message) => expect(asksForWebSearch(message)).toBe(false));
});

describe('asksForLocalFile', () => {
  it.each([
    'find the folder from my device that file name is writ petition',
    'Search my computer for the Ravi bail petition file',
    'open the file named divorce_meenakshi from my laptop',
    'en system la writ petition file ah thedu',
    'என் கணினியில் writ petition கோப்பு தேடு',
    "I don't know where the bail petition file is, find it",
    'ravi bail petition file enga irukku theriyala, thedi kudu',
    'i dont know where is my file is the name of the file is writ petition will u check and say me where it is from my file explore',
    'I WANT you to check the folder present i will give u the name o the folder LawyerAI – Complete RAG Research, Analysis and Development Work',
    'please review the folder named Ravi bail case',
    'where is the writ petition file',
    'I cannot find the Ravi bail petition document',
    'எனக்கு அந்த ஃபைல் எங்கே இருக்குன்னு தெரியல, தேடி கொடு',
  ])('is a local file request: %s', (message) => expect(asksForLocalFile(message)).toBe(true));

  it.each([
    'What is anticipatory bail?',
    'Draft a divorce petition in the Family Court, Chennai',
    'Find the landlord name in the documents',
    'hi',
    'Explain how to find a good lawyer in Chennai',
    'Where is the Madras High Court located?',
    'Which document says where the rent is payable?',
    'What is the document where the landlord is named?',
    'Check the rent clause in the lease',
    'Review the name of the tenant in the documents',
  ])('is not: %s', (message) => expect(asksForLocalFile(message)).toBe(false));
});
