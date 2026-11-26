import { describe, expect, it } from 'vitest';
import { asksForLocalFile } from './desktop-intent';

describe('asksForLocalFile', () => {
  it.each([
    'find the folder from my device that file name is writ petition',
    'Search my computer for the Ravi bail petition file',
    'open the file named divorce_meenakshi from my laptop',
    'en system la writ petition file ah thedu',
    'என் கணினியில் writ petition கோப்பு தேடு',
  ])('is a local file request: %s', (message) => expect(asksForLocalFile(message)).toBe(true));

  it.each([
    'What is anticipatory bail?',
    'Draft a divorce petition in the Family Court, Chennai',
    'Find the landlord name in the documents',
    'hi',
    'Explain how to find a good lawyer in Chennai',
  ])('is not: %s', (message) => expect(asksForLocalFile(message)).toBe(false));
});
