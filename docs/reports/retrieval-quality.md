# Retrieval-quality evaluation (A5)

**Level: seed-document smoke test (invented corpus, author labels): NOT a real retrieval evaluation, NOT a golden-question evaluation.**

Embedder: multilingual-e5-base (real model, invented documents). Answer model: simulated-extractive. Token counter: gemma. Scenarios: 14. Evidence cap: 4 sources (tighter than production, to make selection matter on a tiny corpus).

Evaluation levels:

- unit/integration tests: pass/fail checks of each rule (pytest)
- seed-document smoke test: THIS report (invented corpus, author labels)
- real retrieval evaluation: not run (needs real documents with approved labels)
- lawyer-approved golden-question evaluation: not run (no approved questions yet)

## Overall

| config | precision | relevant_recall | required_missing | irrelevant | duplicates | documents | sections | sources | evidence_tokens | blending_risk | forbidden | retrieval_calls | latency_ms | required_found_rate | conflict_present | refusal_correct | answer_complete | citations | citations_relevant | exact_quotes | blended_claims | exact_quote_rate |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| baseline | 0.339 | 0.905 | 0.0 | 2.0 | 0.0 | 2.0 | 2.643 | 3.143 | 389.143 | 0.786 | 0.0 | 2.143 | 396.279 | 1.0 | 1.0 | 0.857 | 0.571 | 0.786 | 0.714 | 0.786 | 0.0 | 1.0 |
| diversity | 0.339 | 0.905 | 0.0 | 2.0 | 0.0 | 2.071 | 2.714 | 3.143 | 387.786 | 0.786 | 0.0 | 2.143 | 82.514 | 1.0 | 1.0 | 0.857 | 0.571 | 0.786 | 0.714 | 0.786 | 0.0 | 1.0 |
| diversity+expansion | 0.339 | 0.905 | 0.0 | 2.0 | 0.0 | 2.071 | 2.714 | 3.143 | 387.786 | 0.786 | 0.0 | 2.143 | 123.886 | 1.0 | 1.0 | 0.857 | 0.571 | 0.786 | 0.714 | 0.786 | 0.0 | 1.0 |
| diversity+parent_section | 0.339 | 0.905 | 0.0 | 2.0 | 0.0 | 2.071 | 2.714 | 3.143 | 387.786 | 0.786 | 0.0 | 2.143 | 80.979 | 1.0 | 1.0 | 0.857 | 0.571 | 0.786 | 0.714 | 0.786 | 0.0 | 1.0 |
| diversity+table | 0.339 | 0.905 | 0.0 | 2.0 | 0.0 | 2.071 | 2.714 | 3.143 | 315.0 | 0.786 | 0.0 | 2.143 | 110.514 | 1.0 | 1.0 | 0.857 | 0.571 | 0.786 | 0.714 | 0.786 | 0.0 | 1.0 |
| diversity+compression | 0.339 | 0.905 | 0.0 | 2.0 | 0.0 | 2.071 | 2.714 | 3.143 | 383.357 | 0.786 | 0.0 | 2.143 | 60.729 | 1.0 | 1.0 | 0.857 | 0.571 | 0.786 | 0.714 | 0.786 | 0.0 | 1.0 |
| quality-all | 0.339 | 0.905 | 0.0 | 2.0 | 0.0 | 2.071 | 2.714 | 3.143 | 310.571 | 0.786 | 0.0 | 2.143 | 126.771 | 1.0 | 1.0 | 0.857 | 0.571 | 0.786 | 0.714 | 0.786 | 0.0 | 1.0 |
| baseline+rerank-heuristic | 0.339 | 0.905 | 0.0 | 2.0 | 0.0 | 2.071 | 2.643 | 3.143 | 387.214 | 0.929 | 0.0 | 2.143 | 129.386 | 1.0 | 1.0 | 0.857 | 0.571 | 0.786 | 0.786 | 0.786 | 0.0 | 1.0 |
| baseline+rerank-mmarco | 0.357 | 0.929 | 0.0 | 1.929 | 0.0 | 2.357 | 2.643 | 3.143 | 340.429 | 0.786 | 0.0 | 2.143 | 1668.593 | 1.0 | 1.0 | 0.857 | 0.571 | 0.786 | 0.786 | 0.786 | 0.0 | 1.0 |
| baseline+rerank-bge | 0.357 | 0.929 | 0.0 | 1.929 | 0.0 | 2.286 | 2.786 | 3.143 | 424.5 | 0.786 | 0.0 | 2.143 | 12884.479 | 1.0 | 1.0 | 0.857 | 0.571 | 0.786 | 0.786 | 0.786 | 0.0 | 1.0 |
| quality-all+rerank-mmarco | 0.357 | 0.929 | 0.0 | 1.929 | 0.0 | 2.429 | 2.714 | 3.143 | 282.429 | 0.857 | 0.0 | 2.143 | 1266.871 | 1.0 | 1.0 | 0.857 | 0.571 | 0.786 | 0.786 | 0.786 | 0.0 | 1.0 |
| quality-all+rerank-bge | 0.357 | 0.929 | 0.0 | 1.929 | 0.0 | 2.286 | 2.786 | 3.143 | 325.857 | 0.786 | 0.0 | 2.143 | 12944.55 | 1.0 | 1.0 | 0.857 | 0.571 | 0.786 | 0.786 | 0.786 | 0.0 | 1.0 |

## english

| config | precision | recall | required found | duplicates | tokens | blending risk | conflict | refusal ok | complete | latency ms |
|---|---|---|---|---|---|---|---|---|---|---|
| baseline | 0.25 | 0.909 | 1.0 | 0.0 | 437.545 | 1.0 | 1.0 | 0.909 | 0.545 | 263.264 |
| diversity | 0.25 | 0.909 | 1.0 | 0.0 | 435.818 | 1.0 | 1.0 | 0.909 | 0.545 | 68.627 |
| diversity+expansion | 0.25 | 0.909 | 1.0 | 0.0 | 435.818 | 1.0 | 1.0 | 0.909 | 0.545 | 93.373 |
| diversity+parent_section | 0.25 | 0.909 | 1.0 | 0.0 | 435.818 | 1.0 | 1.0 | 0.909 | 0.545 | 85.173 |
| diversity+table | 0.25 | 0.909 | 1.0 | 0.0 | 343.182 | 1.0 | 1.0 | 0.909 | 0.545 | 103.8 |
| diversity+compression | 0.25 | 0.909 | 1.0 | 0.0 | 431.091 | 1.0 | 1.0 | 0.909 | 0.545 | 60.964 |
| quality-all | 0.25 | 0.909 | 1.0 | 0.0 | 338.455 | 1.0 | 1.0 | 0.909 | 0.545 | 132.236 |
| baseline+rerank-heuristic | 0.25 | 0.909 | 1.0 | 0.0 | 435.091 | 1.182 | 1.0 | 0.909 | 0.545 | 138.536 |
| baseline+rerank-mmarco | 0.273 | 0.939 | 1.0 | 0.0 | 375.545 | 1.0 | 1.0 | 0.909 | 0.545 | 1982.773 |
| baseline+rerank-bge | 0.273 | 0.939 | 1.0 | 0.0 | 482.182 | 1.0 | 1.0 | 0.909 | 0.545 | 15074.691 |
| quality-all+rerank-mmarco | 0.273 | 0.939 | 1.0 | 0.0 | 302.636 | 1.091 | 1.0 | 0.909 | 0.545 | 1346.482 |
| quality-all+rerank-bge | 0.273 | 0.939 | 1.0 | 0.0 | 357.545 | 1.0 | 1.0 | 0.909 | 0.545 | 14650.864 |

## tamil

| config | precision | recall | required found | duplicates | tokens | blending risk | conflict | refusal ok | complete | latency ms |
|---|---|---|---|---|---|---|---|---|---|---|
| baseline | 0.75 | 0.834 | 1.0 | 0.0 | 239.0 | 0.0 | None | 0.5 | 0.5 | 843.8 |
| diversity | 0.75 | 0.834 | 1.0 | 0.0 | 239.0 | 0.0 | None | 0.5 | 0.5 | 168.15 |
| diversity+expansion | 0.75 | 0.834 | 1.0 | 0.0 | 239.0 | 0.0 | None | 0.5 | 0.5 | 199.8 |
| diversity+parent_section | 0.75 | 0.834 | 1.0 | 0.0 | 239.0 | 0.0 | None | 0.5 | 0.5 | 63.7 |
| diversity+table | 0.75 | 0.834 | 1.0 | 0.0 | 239.0 | 0.0 | None | 0.5 | 0.5 | 168.7 |
| diversity+compression | 0.75 | 0.834 | 1.0 | 0.0 | 234.0 | 0.0 | None | 0.5 | 0.5 | 55.85 |
| quality-all | 0.75 | 0.834 | 1.0 | 0.0 | 234.0 | 0.0 | None | 0.5 | 0.5 | 103.15 |
| baseline+rerank-heuristic | 0.75 | 0.834 | 1.0 | 0.0 | 239.0 | 0.0 | None | 0.5 | 0.5 | 91.85 |
| baseline+rerank-mmarco | 0.75 | 0.834 | 1.0 | 0.0 | 239.0 | 0.0 | None | 0.5 | 0.5 | 687.5 |
| baseline+rerank-bge | 0.75 | 0.834 | 1.0 | 0.0 | 241.0 | 0.0 | None | 0.5 | 0.5 | 6589.0 |
| quality-all+rerank-mmarco | 0.75 | 0.834 | 1.0 | 0.0 | 234.0 | 0.0 | None | 0.5 | 0.5 | 1377.7 |
| quality-all+rerank-bge | 0.75 | 0.834 | 1.0 | 0.0 | 236.0 | 0.0 | None | 0.5 | 0.5 | 8721.4 |

## mixed

| config | precision | recall | required found | duplicates | tokens | blending risk | conflict | refusal ok | complete | latency ms |
|---|---|---|---|---|---|---|---|---|---|---|
| baseline | 0.5 | 1.0 | 1.0 | 0.0 | 157.0 | 0.0 | None | 1.0 | 1.0 | 964.4 |
| diversity | 0.5 | 1.0 | 1.0 | 0.0 | 157.0 | 0.0 | None | 1.0 | 1.0 | 64.0 |
| diversity+expansion | 0.5 | 1.0 | 1.0 | 0.0 | 157.0 | 0.0 | None | 1.0 | 1.0 | 307.7 |
| diversity+parent_section | 0.5 | 1.0 | 1.0 | 0.0 | 157.0 | 0.0 | None | 1.0 | 1.0 | 69.4 |
| diversity+table | 0.5 | 1.0 | 1.0 | 0.0 | 157.0 | 0.0 | None | 1.0 | 1.0 | 68.0 |
| diversity+compression | 0.5 | 1.0 | 1.0 | 0.0 | 157.0 | 0.0 | None | 1.0 | 1.0 | 67.9 |
| quality-all | 0.5 | 1.0 | 1.0 | 0.0 | 157.0 | 0.0 | None | 1.0 | 1.0 | 113.9 |
| baseline+rerank-heuristic | 0.5 | 1.0 | 1.0 | 0.0 | 157.0 | 0.0 | None | 1.0 | 1.0 | 103.8 |
| baseline+rerank-mmarco | 0.5 | 1.0 | 1.0 | 0.0 | 157.0 | 0.0 | None | 1.0 | 1.0 | 174.8 |
| baseline+rerank-bge | 0.5 | 1.0 | 1.0 | 0.0 | 157.0 | 0.0 | None | 1.0 | 1.0 | 1383.1 |
| quality-all+rerank-mmarco | 0.5 | 1.0 | 1.0 | 0.0 | 157.0 | 0.0 | None | 1.0 | 1.0 | 169.5 |
| quality-all+rerank-bge | 0.5 | 1.0 | 1.0 | 0.0 | 157.0 | 0.0 | None | 1.0 | 1.0 | 2621.4 |

## timeline

| config | precision | recall | required found | duplicates | tokens | blending risk | conflict | refusal ok | complete | latency ms |
|---|---|---|---|---|---|---|---|---|---|---|
| baseline | 0.375 | 0.75 | 1.0 | 0.0 | 332.0 | 1.0 | 1.0 | 1.0 | 1.0 | 524.65 |
| diversity | 0.375 | 0.75 | 1.0 | 0.0 | 327.25 | 1.0 | 1.0 | 1.0 | 1.0 | 127.45 |
| diversity+expansion | 0.375 | 0.75 | 1.0 | 0.0 | 327.25 | 1.0 | 1.0 | 1.0 | 1.0 | 74.375 |
| diversity+parent_section | 0.375 | 0.75 | 1.0 | 0.0 | 327.25 | 1.0 | 1.0 | 1.0 | 1.0 | 87.2 |
| diversity+table | 0.375 | 0.75 | 1.0 | 0.0 | 327.25 | 1.0 | 1.0 | 1.0 | 1.0 | 167.6 |
| diversity+compression | 0.375 | 0.75 | 1.0 | 0.0 | 318.25 | 1.0 | 1.0 | 1.0 | 1.0 | 66.425 |
| quality-all | 0.375 | 0.75 | 1.0 | 0.0 | 318.25 | 1.0 | 1.0 | 1.0 | 1.0 | 166.05 |
| baseline+rerank-heuristic | 0.375 | 0.75 | 1.0 | 0.0 | 326.75 | 1.25 | 1.0 | 1.0 | 1.0 | 162.0 |
| baseline+rerank-mmarco | 0.438 | 0.834 | 1.0 | 0.0 | 324.75 | 1.0 | 1.0 | 1.0 | 1.0 | 1960.375 |
| baseline+rerank-bge | 0.438 | 0.834 | 1.0 | 0.0 | 327.75 | 1.0 | 1.0 | 1.0 | 1.0 | 18798.825 |
| quality-all+rerank-mmarco | 0.438 | 0.834 | 1.0 | 0.0 | 317.25 | 1.0 | 1.0 | 1.0 | 1.0 | 1899.15 |
| quality-all+rerank-bge | 0.438 | 0.834 | 1.0 | 0.0 | 320.25 | 1.0 | 1.0 | 1.0 | 1.0 | 11452.325 |

## table

| config | precision | recall | required found | duplicates | tokens | blending risk | conflict | refusal ok | complete | latency ms |
|---|---|---|---|---|---|---|---|---|---|---|
| baseline | 0.25 | 1.0 | 1.0 | 0.0 | 915.0 | 1.333 | None | 0.667 | 0.333 | 177.067 |
| diversity | 0.25 | 1.0 | 1.0 | 0.0 | 915.0 | 1.333 | None | 0.667 | 0.333 | 78.633 |
| diversity+expansion | 0.25 | 1.0 | 1.0 | 0.0 | 915.0 | 1.333 | None | 0.667 | 0.333 | 159.567 |
| diversity+parent_section | 0.25 | 1.0 | 1.0 | 0.0 | 915.0 | 1.333 | None | 0.667 | 0.333 | 81.033 |
| diversity+table | 0.25 | 1.0 | 1.0 | 0.0 | 568.667 | 1.333 | None | 0.667 | 0.333 | 63.067 |
| diversity+compression | 0.25 | 1.0 | 1.0 | 0.0 | 915.0 | 1.333 | None | 0.667 | 0.333 | 62.367 |
| quality-all | 0.25 | 1.0 | 1.0 | 0.0 | 568.667 | 1.333 | None | 0.667 | 0.333 | 87.7 |
| baseline+rerank-heuristic | 0.25 | 1.0 | 1.0 | 0.0 | 915.0 | 1.333 | None | 0.667 | 0.333 | 97.1 |
| baseline+rerank-mmarco | 0.25 | 1.0 | 1.0 | 0.0 | 717.667 | 1.667 | None | 0.667 | 0.333 | 2960.4 |
| baseline+rerank-bge | 0.25 | 1.0 | 1.0 | 0.0 | 906.333 | 1.333 | None | 0.667 | 0.333 | 18891.6 |
| quality-all+rerank-mmarco | 0.25 | 1.0 | 1.0 | 0.0 | 466.667 | 1.667 | None | 0.667 | 0.333 | 1535.333 |
| quality-all+rerank-bge | 0.25 | 1.0 | 1.0 | 0.0 | 560.0 | 1.333 | None | 0.667 | 0.333 | 27072.7 |

## conflict

| config | precision | recall | required found | duplicates | tokens | blending risk | conflict | refusal ok | complete | latency ms |
|---|---|---|---|---|---|---|---|---|---|---|
| baseline | 0.5 | 1.0 | 1.0 | 0.0 | 322.0 | 0.0 | 1.0 | 1.0 | 1.0 | 592.9 |
| diversity | 0.5 | 1.0 | 1.0 | 0.0 | 322.0 | 0.0 | 1.0 | 1.0 | 1.0 | 86.7 |
| diversity+expansion | 0.5 | 1.0 | 1.0 | 0.0 | 322.0 | 0.0 | 1.0 | 1.0 | 1.0 | 66.0 |
| diversity+parent_section | 0.5 | 1.0 | 1.0 | 0.0 | 322.0 | 0.0 | 1.0 | 1.0 | 1.0 | 74.6 |
| diversity+table | 0.5 | 1.0 | 1.0 | 0.0 | 322.0 | 0.0 | 1.0 | 1.0 | 1.0 | 243.8 |
| diversity+compression | 0.5 | 1.0 | 1.0 | 0.0 | 316.0 | 0.0 | 1.0 | 1.0 | 1.0 | 66.4 |
| quality-all | 0.5 | 1.0 | 1.0 | 0.0 | 316.0 | 0.0 | 1.0 | 1.0 | 1.0 | 100.3 |
| baseline+rerank-heuristic | 0.5 | 1.0 | 1.0 | 0.0 | 301.0 | 1.0 | 1.0 | 1.0 | 1.0 | 80.5 |
| baseline+rerank-mmarco | 0.5 | 1.0 | 1.0 | 0.0 | 301.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1751.2 |
| baseline+rerank-bge | 0.5 | 1.0 | 1.0 | 0.0 | 302.0 | 1.0 | 1.0 | 1.0 | 1.0 | 15968.7 |
| quality-all+rerank-mmarco | 0.5 | 1.0 | 1.0 | 0.0 | 301.0 | 1.0 | 1.0 | 1.0 | 1.0 | 2541.5 |
| quality-all+rerank-bge | 0.5 | 1.0 | 1.0 | 0.0 | 302.0 | 1.0 | 1.0 | 1.0 | 1.0 | 11129.3 |

## insufficient

| config | precision | recall | required found | duplicates | tokens | blending risk | conflict | refusal ok | complete | latency ms |
|---|---|---|---|---|---|---|---|---|---|---|
| baseline | 0.0 | 1.0 | 0.0 | 0.0 | 0.0 | 0.0 | None | 1.0 | 0.0 | 444.85 |
| diversity | 0.0 | 1.0 | 0.0 | 0.0 | 0.0 | 0.0 | None | 1.0 | 0.0 | 37.2 |
| diversity+expansion | 0.0 | 1.0 | 0.0 | 0.0 | 0.0 | 0.0 | None | 1.0 | 0.0 | 43.9 |
| diversity+parent_section | 0.0 | 1.0 | 0.0 | 0.0 | 0.0 | 0.0 | None | 1.0 | 0.0 | 49.95 |
| diversity+table | 0.0 | 1.0 | 0.0 | 0.0 | 0.0 | 0.0 | None | 1.0 | 0.0 | 148.25 |
| diversity+compression | 0.0 | 1.0 | 0.0 | 0.0 | 0.0 | 0.0 | None | 1.0 | 0.0 | 37.5 |
| quality-all | 0.0 | 1.0 | 0.0 | 0.0 | 0.0 | 0.0 | None | 1.0 | 0.0 | 61.75 |
| baseline+rerank-heuristic | 0.0 | 1.0 | 0.0 | 0.0 | 0.0 | 0.0 | None | 1.0 | 0.0 | 109.35 |
| baseline+rerank-mmarco | 0.0 | 1.0 | 0.0 | 0.0 | 0.0 | 0.0 | None | 1.0 | 0.0 | 41.35 |
| baseline+rerank-bge | 0.0 | 1.0 | 0.0 | 0.0 | 0.0 | 0.0 | None | 1.0 | 0.0 | 49.65 |
| quality-all+rerank-mmarco | 0.0 | 1.0 | 0.0 | 0.0 | 0.0 | 0.0 | None | 1.0 | 0.0 | 64.85 |
| quality-all+rerank-bge | 0.0 | 1.0 | 0.0 | 0.0 | 0.0 | 0.0 | None | 1.0 | 0.0 | 162.05 |
