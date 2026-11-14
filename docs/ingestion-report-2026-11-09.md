# Ingestion report: 9 Nov 2026

Source: the live database after the full reload (3,255 source files). Every number below is counted, none is estimated.
The per-file list with file names is **not** in this repo (case files never go in git). It is here:
`F:\Lawyer Ai\reports\ingestion-report-2026-11-09.csv` (open in Excel; one row per file).

## 1. The short answer

- **19,423 is the total number of pages read, not the number that are not searchable.**
- **18,332 pages (94.4%) are searchable** (stored as chunks with a vector). **1,091 pages (5.6%) are not**, and every one of them has a reason (section 3).
- 36,042 chunks are stored and **all 36,042 have a vector**. 0 chunks are unreadable.
- 1,959 files have searchable content in the vector DB. 806 more are images held for a person, 325 are duplicates of files already stored.

## 2. Files: 3,316 rows (3,255 source files plus 61 files unpacked from zip archives)

| What happened to the file | Files | Share |
|---|---:|---:|
| In the vector DB: every readable page searchable | 1,732 | 52.2% |
| Partly in the vector DB (some pages held for review) | 227 | 6.8% |
| Needs review: nothing searchable yet | 112 | 3.4% |
| Image held in the Images tab (800 photos, 6 ID cards) | 806 | 24.3% |
| Duplicate: same content already stored | 325 | 9.8% |
| Skipped by rule (73 Word temp files `~$`, 4 `.ini`, 3 others) | 80 | 2.4% |
| Failed or rejected | 30 | 0.9% |
| Other (3 zip archives that were unpacked, 1 Windows shortcut) | 4 | 0.1% |

- **Failed (30):** 14 unsupported or junk files inside print packages, 10 empty files, 5 password-protected PDFs, 1 `.xls` whose content does not match its extension.
- **Needs review (112):** 65 PDFs, 35 images (scans with little readable text), 12 Word files.
- **Images:** 31 image files were read as documents (text found) and are in the vector DB. 800 photos and 6 ID card images are held, as intended.

## 3. Pages: 19,423 read

| | Pages | Share |
|---|---:|---:|
| **Searchable: native text** | 17,490 | 90.0% |
| **Searchable: OCR** | 842 | 4.3% |
| **Not searchable** | **1,091** | **5.6%** |

Why the 1,091 are not searchable:

| Reason | Pages | Kind |
|---|---:|---|
| Blank page, nothing printed | 384 | skipped on purpose |
| Photo-only page (cut out to the Images tab) | 56 | skipped on purpose |
| Page has no text | 30 | skipped on purpose |
| Table too uncertain | 228 | **held for review** |
| OCR confidence below 0.70 or unreadable | 196 | **held for review** |
| Old Tamil font text failed the sanity check | 128 | **held for review** |
| ID card page (PAN, Aadhaar, licence...) | 65 | held on purpose, never searchable |
| OCR found no text | 4 | failed |

So 470 pages are skipped because there is nothing to read, and 617 are real content waiting for a person to approve or reject (the dashboard shows 621: those 617 plus the 4 failed).

## 4. Text quality

- Scorecard: **97.3 (A)** (was 95.6). Readable chunks 33,038, doubtful 3,004 (8%), unreadable 0.
- Chunks with a missing Tamil letter (`□`): **2,443 in 29 documents** (was 5,570 in 27). The decoder fixes cleared about 56%. The rest come from other symbol fonts that still need work.
- The search test (vector similarity only, search itself is not built yet): top-5 18.3%, top-1 15%.

## 5. Metadata (by document, 1,961 documents)

| Field | Filled |
|---|---:|
| Client folder | 90% |
| Document type | 76% |
| Date | 57% |
| Title from the page heading | 57% |
| Court | 27% |
| Case number | 8% |
| Petitioner | 8% |

Court, case number and petitioner are empty for most files because most files are letters, deeds and notices, not court filings.

## 6. Privacy

247 documents (398 chunks) contain Aadhaar or PAN-like numbers. They are flagged in the chunk metadata but still stored. 65 ID card pages and 6 ID card images are held out of the database.

## 7. What needs a person, and what to do next

1. **617 held pages in about 340 files:** approve or reject them on the "Pages needing review" screen.
2. **806 held images:** the Images tab (OK sends one into the pipeline).
3. **112 files with nothing searchable** and **30 failed files:** the CSV lists each with its reason.
4. **Engineering next:** the 2,443 chunks with a missing Tamil letter, redaction of ID numbers, 228 uncertain tables, and keyword search next to the vector search (not built yet).
