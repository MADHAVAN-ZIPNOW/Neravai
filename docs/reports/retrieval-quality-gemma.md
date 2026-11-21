# Retrieval-quality evaluation (A5)

**Level: seed-document smoke test (invented corpus, author labels): NOT a real retrieval evaluation, NOT a golden-question evaluation.**

Embedder: multilingual-e5-base (real model, invented documents). Answer model: gemma. Token counter: gemma. Scenarios: 14. Evidence cap: 4 sources (tighter than production, to make selection matter on a tiny corpus).

Evaluation levels:

- unit/integration tests: pass/fail checks of each rule (pytest)
- seed-document smoke test: THIS report (invented corpus, author labels)
- real retrieval evaluation: not run (needs real documents with approved labels)
- lawyer-approved golden-question evaluation: not run (no approved questions yet)

## Overall

| config | precision | relevant_recall | required_missing | irrelevant | duplicates | documents | sections | sources | evidence_tokens | blending_risk | forbidden | retrieval_calls | latency_ms | required_found_rate | conflict_present | refusal_correct | answer_complete | citations | citations_relevant | exact_quotes | blended_claims | exact_quote_rate |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| baseline | 0.339 | 0.905 | 0.0 | 2.0 | 0.0 | 2.0 | 2.643 | 3.143 | 389.143 | 0.786 | 0.0 | 2.143 | 18339.136 | 1.0 | 1.0 | 0.929 | 0.714 | 0.929 | 0.929 | 0.929 | 0.0 | 1.0 |
| diversity+table | 0.339 | 0.905 | 0.0 | 2.0 | 0.0 | 2.071 | 2.714 | 3.143 | 315.0 | 0.786 | 0.0 | 2.143 | 21279.643 | 1.0 | 1.0 | 0.857 | 0.643 | 0.857 | 0.857 | 0.857 | 0.0 | 1.0 |
| quality-all | 0.339 | 0.905 | 0.0 | 2.0 | 0.0 | 2.071 | 2.714 | 3.143 | 310.571 | 0.786 | 0.0 | 2.143 | 21648.121 | 1.0 | 1.0 | 0.857 | 0.643 | 0.857 | 0.857 | 0.857 | 0.0 | 1.0 |
| quality-all+rerank-mmarco | 0.357 | 0.929 | 0.0 | 1.929 | 0.0 | 2.429 | 2.714 | 3.143 | 282.429 | 0.857 | 0.0 | 2.143 | 21034.564 | 1.0 | 1.0 | 0.857 | 0.643 | 0.929 | 0.929 | 1.0 | 0.0 | 1.0 |

## english

| config | precision | recall | required found | duplicates | tokens | blending risk | conflict | refusal ok | complete | latency ms |
|---|---|---|---|---|---|---|---|---|---|---|
| baseline | 0.25 | 0.909 | 1.0 | 0.0 | 437.545 | 1.0 | 1.0 | 0.909 | 0.636 | 16374.145 |
| diversity+table | 0.25 | 0.909 | 1.0 | 0.0 | 343.182 | 1.0 | 1.0 | 0.818 | 0.545 | 18019.755 |
| quality-all | 0.25 | 0.909 | 1.0 | 0.0 | 338.455 | 1.0 | 1.0 | 0.818 | 0.545 | 20010.082 |
| quality-all+rerank-mmarco | 0.273 | 0.939 | 1.0 | 0.0 | 302.636 | 1.091 | 1.0 | 0.818 | 0.545 | 20019.018 |

## tamil

| config | precision | recall | required found | duplicates | tokens | blending risk | conflict | refusal ok | complete | latency ms |
|---|---|---|---|---|---|---|---|---|---|---|
| baseline | 0.75 | 0.834 | 1.0 | 0.0 | 239.0 | 0.0 | None | 1.0 | 1.0 | 28920.7 |
| diversity+table | 0.75 | 0.834 | 1.0 | 0.0 | 239.0 | 0.0 | None | 1.0 | 1.0 | 37809.8 |
| quality-all | 0.75 | 0.834 | 1.0 | 0.0 | 234.0 | 0.0 | None | 1.0 | 1.0 | 32188.95 |
| quality-all+rerank-mmarco | 0.75 | 0.834 | 1.0 | 0.0 | 234.0 | 0.0 | None | 1.0 | 1.0 | 28536.65 |

## mixed

| config | precision | recall | required found | duplicates | tokens | blending risk | conflict | refusal ok | complete | latency ms |
|---|---|---|---|---|---|---|---|---|---|---|
| baseline | 0.5 | 1.0 | 1.0 | 0.0 | 157.0 | 0.0 | None | 1.0 | 1.0 | 18790.9 |
| diversity+table | 0.5 | 1.0 | 1.0 | 0.0 | 157.0 | 0.0 | None | 1.0 | 1.0 | 24078.1 |
| quality-all | 0.5 | 1.0 | 1.0 | 0.0 | 157.0 | 0.0 | None | 1.0 | 1.0 | 18584.9 |
| quality-all+rerank-mmarco | 0.5 | 1.0 | 1.0 | 0.0 | 157.0 | 0.0 | None | 1.0 | 1.0 | 17201.4 |

## timeline

| config | precision | recall | required found | duplicates | tokens | blending risk | conflict | refusal ok | complete | latency ms |
|---|---|---|---|---|---|---|---|---|---|---|
| baseline | 0.375 | 0.75 | 1.0 | 0.0 | 332.0 | 1.0 | 1.0 | 1.0 | 1.0 | 17584.05 |
| diversity+table | 0.375 | 0.75 | 1.0 | 0.0 | 327.25 | 1.0 | 1.0 | 1.0 | 1.0 | 25041.0 |
| quality-all | 0.375 | 0.75 | 1.0 | 0.0 | 318.25 | 1.0 | 1.0 | 1.0 | 1.0 | 22089.325 |
| quality-all+rerank-mmarco | 0.438 | 0.834 | 1.0 | 0.0 | 317.25 | 1.0 | 1.0 | 1.0 | 1.0 | 28662.175 |

## table

| config | precision | recall | required found | duplicates | tokens | blending risk | conflict | refusal ok | complete | latency ms |
|---|---|---|---|---|---|---|---|---|---|---|
| baseline | 0.25 | 1.0 | 1.0 | 0.0 | 915.0 | 1.333 | None | 0.667 | 0.667 | 21577.1 |
| diversity+table | 0.25 | 1.0 | 1.0 | 0.0 | 568.667 | 1.333 | None | 0.333 | 0.333 | 21117.5 |
| quality-all | 0.25 | 1.0 | 1.0 | 0.0 | 568.667 | 1.333 | None | 0.333 | 0.333 | 27669.167 |
| quality-all+rerank-mmarco | 0.25 | 1.0 | 1.0 | 0.0 | 466.667 | 1.667 | None | 0.333 | 0.333 | 21098.7 |

## conflict

| config | precision | recall | required found | duplicates | tokens | blending risk | conflict | refusal ok | complete | latency ms |
|---|---|---|---|---|---|---|---|---|---|---|
| baseline | 0.5 | 1.0 | 1.0 | 0.0 | 322.0 | 0.0 | 1.0 | 1.0 | 1.0 | 8323.7 |
| diversity+table | 0.5 | 1.0 | 1.0 | 0.0 | 322.0 | 0.0 | 1.0 | 1.0 | 1.0 | 24886.3 |
| quality-all | 0.5 | 1.0 | 1.0 | 0.0 | 316.0 | 0.0 | 1.0 | 1.0 | 1.0 | 22623.9 |
| quality-all+rerank-mmarco | 0.5 | 1.0 | 1.0 | 0.0 | 301.0 | 1.0 | 1.0 | 1.0 | 1.0 | 21475.5 |

## insufficient

| config | precision | recall | required found | duplicates | tokens | blending risk | conflict | refusal ok | complete | latency ms |
|---|---|---|---|---|---|---|---|---|---|---|
| baseline | 0.0 | 1.0 | 0.0 | 0.0 | 0.0 | 0.0 | None | 1.0 | 0.0 | 177.8 |
| diversity+table | 0.0 | 1.0 | 0.0 | 0.0 | 0.0 | 0.0 | None | 1.0 | 0.0 | 43.75 |
| quality-all | 0.0 | 1.0 | 0.0 | 0.0 | 0.0 | 0.0 | None | 1.0 | 0.0 | 40.45 |
| quality-all+rerank-mmarco | 0.0 | 1.0 | 0.0 | 0.0 | 0.0 | 0.0 | None | 1.0 | 0.0 | 38.7 |
