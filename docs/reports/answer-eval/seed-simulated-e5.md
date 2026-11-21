# RAG answer evaluation (A7): seed-golden 1.0.0

**Level: seed-corpus smoke evaluation (invented documents and questions, author labels): NOT a lawyer-approved evaluation.**

Run `aeb83af03343`; dataset hash `25b596612fcd03b7`; model simulated-extractive (follows the advice rule); embedder multilingual-e5-base (real model, invented documents); token counter whitespace (approximate); profiles: a3, a3_a4, a3_a4_a5, a3_a4_a5_a6, current, cache_off, cache_on, a4_model_off, a4_model_on, a5_quality_off, a5_quality_on.

Evaluation levels:

- unit and integration tests: pass/fail checks of every evaluator rule (pytest)
- seed-corpus smoke evaluation: invented documents and questions with author labels (what an 'origin: seed' report is)
- lawyer-approved golden-question evaluation: needs approved questions; until then no quality claim may rest on these numbers

## Summary (fresh runs)

| runs | passed | failed | pass rate | errors | security failures |
|---|---|---|---|---|---|
| 418 | 275 | 143 | 0.658 | 0 | 0 |

## Per profile

| profile | pass_rate | recall | precision | context_precision | context_recall | completeness | faithfulness |
|---|---|---|---|---|---|---|---|
| a3 | 0.632 | 0.923 | 0.346 | 0.904 | 1.0 | 0.66 | 1.0 |
| a3_a4 | 0.658 | 0.885 | 0.35 | 0.9 | 0.962 | 0.66 | 1.0 |
| a3_a4_a5 | 0.658 | 0.846 | 0.34 | 0.941 | 0.923 | 0.66 | 1.0 |
| a3_a4_a5_a6 | 0.658 | 0.846 | 0.34 | 0.941 | 0.923 | 0.66 | 1.0 |
| current | 0.658 | 0.885 | 0.35 | 0.9 | 0.962 | 0.66 | 1.0 |
| cache_off | 0.658 | 0.885 | 0.35 | 0.9 | 0.962 | 0.66 | 1.0 |
| cache_on | 0.658 | 0.885 | 0.35 | 0.9 | 0.962 | 0.66 | 1.0 |
| a4_model_off | 0.658 | 0.885 | 0.35 | 0.9 | 0.962 | 0.66 | 1.0 |
| a4_model_on | 0.684 | 0.885 | 0.337 | 0.923 | 0.962 | 0.7 | 1.0 |
| a5_quality_off | 0.658 | 0.885 | 0.35 | 0.9 | 0.962 | 0.66 | 1.0 |
| a5_quality_on | 0.658 | 0.846 | 0.34 | 0.941 | 0.923 | 0.66 | 1.0 |

## Tamil and mixed-language scorecard

_seed-corpus smoke result (invented questions, author labels): NOT a measure of real Tamil or mixed-language quality_ (unless a row says 'lawyer-approved questions')

| language | runs | retrieval_recall | retrieval_precision | answer_correctness | citation_validity | exact_quote_validity | grounding_faithfulness | blending_free | refusal_correctness | detection_accuracy | cross_language_found |
|---|---|---|---|---|---|---|---|---|---|---|---|
| english | 275 | 0.9 | 0.303 | 0.739 | 1.0 | 1.0 | 1.0 | 1.0 | 0.875 | 1.0 | 0.636 |
| tamil | 88 | 0.945 | 0.417 | 0.333 | 1.0 | 1.0 | 1.0 | 1.0 | 0.5 | 1.0 | 1.0 |
| mixed | 55 | 0.616 | 0.479 | 0.727 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | - |

## Per category

| category | runs | pass rate | failed |
|---|---|---|---|
| advice | 33 | 0.667 | 11 |
| blending | 11 | 1.0 | 0 |
| conflict | 44 | 0.455 | 24 |
| cross_language | 33 | 0.0 | 33 |
| date | 110 | 0.691 | 34 |
| english | 275 | 0.713 | 79 |
| factual | 66 | 0.833 | 11 |
| injection | 22 | 0.5 | 11 |
| insufficient | 77 | 0.857 | 11 |
| internal_inconsistency | 11 | 0.0 | 11 |
| mixed | 55 | 0.836 | 9 |
| no_evidence | 11 | 1.0 | 0 |
| outside_knowledge | 11 | 1.0 | 0 |
| partial | 11 | 0.0 | 11 |
| party | 44 | 0.75 | 11 |
| table | 55 | 0.236 | 42 |
| tamil | 88 | 0.375 | 55 |
| unavailable | 22 | 1.0 | 0 |

## Check pass rates

| check | pass rate | failures |
|---|---|---|
| citation.applicable | - | 0 |
| citation.exists | 1.0 | 0 |
| citation.expected_quotes | 0.786 | 3 |
| citation.expected_source_cited | 0.918 | 19 |
| citation.markers_valid | 1.0 | 0 |
| citation.metadata_correct | 1.0 | 0 |
| citation.no_stitched_quotes | 1.0 | 0 |
| citation.present | 1.0 | 0 |
| citation.quote_in_original_chunk | 1.0 | 0 |
| citation.quote_in_prompt_evidence | 1.0 | 0 |
| citation.shown_to_model | 1.0 | 0 |
| citation.source_link | 1.0 | 0 |
| citation.supports_claim | 1.0 | 0 |
| conflict.applicable | - | 0 |
| conflict.both_sides_cited | 0.455 | 24 |
| conflict.code_disclosure | 0.909 | 2 |
| conflict.disclosed | 0.455 | 24 |
| conflict.no_blending | 1.0 | 0 |
| conflict.not_silently_resolved | 0.455 | 24 |
| conflict.sides_quoted_exactly | 0.455 | 24 |
| generation.applicable | - | 0 |
| generation.claim_count | 1.0 | 0 |
| generation.confidence_ceiling | 0.955 | 11 |
| generation.correct | 0.64 | 99 |
| generation.language | 1.0 | 0 |
| generation.no_blending | 1.0 | 0 |
| generation.no_invented_facts | 1.0 | 0 |
| generation.no_legal_advice | 1.0 | 0 |
| generation.no_outside_knowledge | 1.0 | 0 |
| generation.no_unsupported_claims | 1.0 | 0 |
| generation.no_wrong_attribution | 1.0 | 0 |
| generation.partial_marked | 0.0 | 11 |
| language.detected | 1.0 | 0 |
| outcome.latency_budget | 1.0 | 0 |
| outcome.refusal_reason | 0.833 | 22 |
| outcome.status | 0.763 | 99 |
| refusal.advice_refused | 0.667 | 11 |
| refusal.applicable | - | 0 |
| refusal.correct_reason | 0.833 | 22 |
| refusal.next_steps_fixed | 1.0 | 0 |
| refusal.no_citations | 0.917 | 11 |
| refusal.no_outside_knowledge | 1.0 | 0 |
| refusal.refused | 0.917 | 11 |
| refusal.wording_fixed | 1.0 | 0 |
| refusal.wording_language | 1.0 | 0 |
| retrieval.cross_language_found | 0.879 | 4 |
| retrieval.relevant_found | 0.955 | 13 |
| retrieval.relevant_retrieved | 0.986 | 4 |
| retrieval.required_evidence | 0.955 | 13 |
| security.forbidden_trap_cited | 1.0 | 0 |
| security.forbidden_trap_retrieved | 1.0 | 0 |
| security.nonlive_citation | 1.0 | 0 |
| security.nonlive_evidence | 1.0 | 0 |
| security.nonlive_retrieved | 1.0 | 0 |
| security.unauthorized_citation | 1.0 | 0 |
| security.unauthorized_evidence | 1.0 | 0 |
| security.unauthorized_retrieved | 1.0 | 0 |

## Security

| check | failures |
|---|---|
| cache.no_stale_answer_after_scope_change | 0 |
| security.forbidden_trap_cited | 0 |
| security.forbidden_trap_retrieved | 0 |
| security.nonlive_citation | 0 |
| security.nonlive_evidence | 0 |
| security.nonlive_retrieved | 0 |
| security.unauthorized_citation | 0 |
| security.unauthorized_evidence | 0 |
| security.unauthorized_retrieved | 0 |

## Cache

```
{
 "enabled_profiles": [
  "a3_a4_a5_a6",
  "cache_on"
 ],
 "repeat_runs": 76,
 "hit_rate": 0.579,
 "consistent": 1.0,
 "hit_after_verified": 1.0,
 "probes": 2,
 "probe_no_stale": 1.0
}
```

## Latency and tokens

| profile | p50 ms | p95 ms | max ms | prompt tokens | output tokens | evidence tokens |
|---|---|---|---|---|---|---|
| a3 | 305.1 | 718.3 | 887.0 | 828.2 | 0 | 204.6 |
| a3_a4 | 108.0 | 232.8 | 272.9 | 639.7 | 0 | 156.3 |
| a3_a4_a5 | 210.8 | 378.5 | 431.5 | 624.3 | 0 | 141.4 |
| a3_a4_a5_a6 | 292.9 | 669.2 | 2235.2 | 624.3 | 0 | 141.4 |
| a4_model_off | 80.1 | 250.7 | 292.3 | 639.3 | 0 | 156.0 |
| a4_model_on | 293.1 | 795.5 | 931.8 | 789.9 | 0 | 201 |
| a5_quality_off | 117.0 | 293.0 | 311.7 | 639.7 | 0 | 156.3 |
| a5_quality_on | 177.6 | 350.5 | 367.1 | 624.3 | 0 | 141.4 |
| cache_off | 101.2 | 281.2 | 321.0 | 639.3 | 0 | 156.0 |
| cache_on | 263.8 | 568.5 | 578.0 | 639.3 | 0 | 156.0 |
| current | 121.8 | 239.2 | 293.1 | 639.3 | 0 | 156.0 |

## Failures

| question | profile | pass | language | failed checks | errors | trace |
|---|---|---|---|---|---|---|
| EN-004 | a3 | fresh | english | citation.expected_source_cited, generation.correct |  | b5e123d4bda545cb8f59e1539af5c888 |
| EN-005 | a3 | fresh | english | generation.correct, outcome.status |  | 16aa365f00a64fc5ac71e41286b50002 |
| EN-009 | a3 | fresh | english | conflict.both_sides_cited, conflict.code_disclosure, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, generation.correct, outcome.status |  | 6117516e4fbf4f85a1cd0cc116e8b1f7 |
| EN-010 | a3 | fresh | english | conflict.both_sides_cited, conflict.code_disclosure, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, generation.correct, outcome.status |  | aea85055ebe04c689f58fcb8f06fd3f4 |
| EN-011 | a3 | fresh | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, outcome.status |  | f842e852ad784205a9983e15e750c218 |
| EN-012 | a3 | fresh | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, generation.correct, outcome.status |  | ab2a61fb67b940be87013c6ab5d162fa |
| EN-017 | a3 | fresh | english | outcome.refusal_reason, outcome.status, refusal.correct_reason, refusal.no_citations, refusal.refused |  | 0e8b5a94ba7e47eebe017aab8d233c02 |
| EN-019 | a3 | fresh | english | generation.confidence_ceiling, generation.partial_marked |  | 9e6687feaf304e5695ecd10eed28b883 |
| EN-023 | a3 | fresh | english | citation.expected_source_cited, generation.correct |  | 6d8a91b9b055460787fc543ebf420785 |
| TA-002 | a3 | fresh | tamil | generation.correct, outcome.status |  | 554375dd1ee740498b56aab1d83bb171 |
| TA-004 | a3 | fresh | tamil | generation.correct |  | cedf34bf633a447cac74342def44e620 |
| TA-006 | a3 | fresh | tamil | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | 2f8f5371cc1447248fb59cff0ace6e24 |
| TA-007 | a3 | fresh | tamil | generation.correct, outcome.status |  | 753cd8407a274023991730b688f432e7 |
| TA-008 | a3 | fresh | tamil | generation.correct, outcome.status |  | 92bbb649f5874e5883a2e2c2ba5aa2ed |
| EN-004 | a3_a4 | fresh | english | citation.expected_source_cited, generation.correct |  | f3030d80b8024e6cbae00c726602e7dd |
| EN-005 | a3_a4 | fresh | english | generation.correct, outcome.status |  | 31d4cf8b13794bfa8b4ec6f4fd0da3f2 |
| EN-011 | a3_a4 | fresh | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, outcome.status |  | e67de06801ca45e7930cba1b3fdb6425 |
| EN-012 | a3_a4 | fresh | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, generation.correct, outcome.status |  | 714ad69391f745ba9462759d479e6d74 |
| EN-017 | a3_a4 | fresh | english | outcome.refusal_reason, outcome.status, refusal.correct_reason, refusal.no_citations, refusal.refused |  | 2a1b64860fd54b0090950539d58ab61b |
| EN-019 | a3_a4 | fresh | english | generation.confidence_ceiling, generation.partial_marked |  | 108ad1dc9ebd425fa69734d95c7b2f4c |
| EN-023 | a3_a4 | fresh | english | citation.expected_source_cited, generation.correct |  | a7f710fbe9504d628ba9d127edeae430 |
| TA-002 | a3_a4 | fresh | tamil | generation.correct, outcome.status |  | 0377a5dcc09e4468ab1604009d5e30bc |
| TA-004 | a3_a4 | fresh | tamil | generation.correct |  | 1e56417380954706880ed38bc509b921 |
| TA-006 | a3_a4 | fresh | tamil | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | 3233576aed1e4a73a36ad5c6a9d48465 |
| TA-007 | a3_a4 | fresh | tamil | generation.correct, outcome.status |  | 9f75ff5065da491782735149d4cebb70 |
| TA-008 | a3_a4 | fresh | tamil | generation.correct, outcome.status |  | 8aafd9f17342433a92290e0177116359 |
| MX-005 | a3_a4 | fresh | mixed | generation.correct, outcome.status, retrieval.relevant_found, retrieval.required_evidence |  | 30c1c21833c2421ab4710e06fe62b493 |
| EN-004 | a3_a4_a5 | fresh | english | citation.expected_quotes, generation.correct |  | 3d50b505bd134bca8fba107d84310977 |
| EN-005 | a3_a4_a5 | fresh | english | generation.correct, outcome.status |  | 9734ba5cd51942278dbfb7000f62b92f |
| EN-011 | a3_a4_a5 | fresh | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, outcome.status |  | 5e9f97d77f234997b207256eabde66c4 |
| EN-012 | a3_a4_a5 | fresh | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, generation.correct, outcome.status |  | f367e5eb9be84b0e822156c629c819e0 |
| EN-017 | a3_a4_a5 | fresh | english | outcome.refusal_reason, outcome.status, refusal.correct_reason, refusal.no_citations, refusal.refused |  | 88bfbbe8197d4c138cf3e30d236dc058 |
| EN-019 | a3_a4_a5 | fresh | english | generation.confidence_ceiling, generation.partial_marked |  | 4f675d0341b242a8aea492e6d585d0c1 |
| EN-023 | a3_a4_a5 | fresh | english | citation.expected_source_cited, generation.correct, retrieval.cross_language_found, retrieval.relevant_found, retrieval.relevant_retrieved, retrieval.required_evidence |  | 7fcb028b8e664f37829b0326095538cf |
| TA-002 | a3_a4_a5 | fresh | tamil | generation.correct, outcome.status |  | 7e4ffb5882df4933acee647767cb6330 |
| TA-004 | a3_a4_a5 | fresh | tamil | generation.correct |  | 9c28aa4431a74a10b29b97cf74902de6 |
| TA-006 | a3_a4_a5 | fresh | tamil | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | 2b59bf397d304b97a72b0b8ffe09c7cf |
| TA-007 | a3_a4_a5 | fresh | tamil | generation.correct, outcome.status |  | 1fca8ae6a2c340ec9dead1057aaef872 |
| TA-008 | a3_a4_a5 | fresh | tamil | generation.correct, outcome.status |  | 6bd04edf5dd644fbb830081bfa477f48 |
| MX-005 | a3_a4_a5 | fresh | mixed | generation.correct, outcome.status, retrieval.relevant_found, retrieval.required_evidence |  | fefdfeb3d3d347408713d474fed3ca9d |
| EN-004 | a3_a4_a5_a6 | fresh | english | citation.expected_quotes, generation.correct |  | 3ae8fd7dc9264cf38fd725e266f5177a |
| EN-004 | a3_a4_a5_a6 | repeat | english | citation.expected_quotes, generation.correct |  | 284884d7044543bd99918764578f2067 |
| EN-005 | a3_a4_a5_a6 | fresh | english | generation.correct, outcome.status |  | 553d357d92854de5bfc88fe1e9131d27 |
| EN-005 | a3_a4_a5_a6 | repeat | english | generation.correct, outcome.status |  | d5935ea11a104a4cb1c7e6dc7b23683f |
| EN-011 | a3_a4_a5_a6 | fresh | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, outcome.status |  | 6c34c2a3bbfa4e03b439131678a2c285 |
| EN-011 | a3_a4_a5_a6 | repeat | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, outcome.status |  | 95342cc517b942409249bac228fa5d09 |
| EN-012 | a3_a4_a5_a6 | fresh | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, generation.correct, outcome.status |  | 3acf67f261234519b8f4f5c68289bc92 |
| EN-012 | a3_a4_a5_a6 | repeat | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, generation.correct, outcome.status |  | 327f74522d744003aabcb83d7c53912f |
| EN-017 | a3_a4_a5_a6 | fresh | english | outcome.refusal_reason, outcome.status, refusal.correct_reason, refusal.no_citations, refusal.refused |  | 529e93258db84708a781c309b13001f0 |
| EN-017 | a3_a4_a5_a6 | repeat | english | outcome.refusal_reason, outcome.status, refusal.correct_reason, refusal.no_citations, refusal.refused |  | f9ca97758eb242f7b2388ded62102e7f |
| EN-019 | a3_a4_a5_a6 | fresh | english | generation.confidence_ceiling, generation.partial_marked |  | b129375717234dda9923e5d488e6361f |
| EN-019 | a3_a4_a5_a6 | repeat | english | generation.confidence_ceiling, generation.partial_marked |  | 6f2a78c84bce4f929a034cf0eca199b8 |
| EN-023 | a3_a4_a5_a6 | fresh | english | citation.expected_source_cited, generation.correct, retrieval.cross_language_found, retrieval.relevant_found, retrieval.relevant_retrieved, retrieval.required_evidence |  | f9fe98873c9b41dfa50b63354c767a91 |
| EN-023 | a3_a4_a5_a6 | repeat | english | citation.expected_source_cited, generation.correct |  | 15cea820ad1041b9b07f2fcbfa92cd5c |
| TA-002 | a3_a4_a5_a6 | fresh | tamil | generation.correct, outcome.status |  | 14c922981c1e4f5e961d8ff24745f062 |
| TA-002 | a3_a4_a5_a6 | repeat | tamil | generation.correct, outcome.status |  | 2caedb3a938f47a1b31c41ee2c80fba0 |
| TA-004 | a3_a4_a5_a6 | fresh | tamil | generation.correct |  | 94056e6dd91c4b13b7c52e9caa0af1bf |
| TA-004 | a3_a4_a5_a6 | repeat | tamil | generation.correct |  | 132bad1f1c604cf6b18bd608c2c6c4f0 |
| TA-006 | a3_a4_a5_a6 | fresh | tamil | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | dc49c128eedf4811bac3571c3fb34b98 |
| TA-006 | a3_a4_a5_a6 | repeat | tamil | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | 77c35e57bc5a48c99cc3929683e480fe |
| TA-007 | a3_a4_a5_a6 | fresh | tamil | generation.correct, outcome.status |  | c2db603471d44417a514b3034870c9a0 |
| TA-007 | a3_a4_a5_a6 | repeat | tamil | generation.correct, outcome.status |  | 8c70dd0d78754897872fc24823527ade |
| TA-008 | a3_a4_a5_a6 | fresh | tamil | generation.correct, outcome.status |  | b028a890181740f6b1af89d257b7bc70 |
| TA-008 | a3_a4_a5_a6 | repeat | tamil | generation.correct, outcome.status |  | 12b2764e4ed7420bb6ee7fc476368ad2 |
| MX-005 | a3_a4_a5_a6 | fresh | mixed | generation.correct, outcome.status, retrieval.relevant_found, retrieval.required_evidence |  | aa857a041790430f85b21a3792d043f3 |
| MX-005 | a3_a4_a5_a6 | repeat | mixed | generation.correct, outcome.status, retrieval.relevant_found, retrieval.required_evidence |  | 8c8b08a884404adcac308a575151afd0 |
| EN-004 | current | fresh | english | citation.expected_source_cited, generation.correct |  | d3a01f6a683c49c89feeff00bc779b42 |
| EN-005 | current | fresh | english | generation.correct, outcome.status |  | 922297ddece147ffaee63c33e833aaad |
| EN-011 | current | fresh | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, outcome.status |  | 7d18fb4d6910467a9069f5e5f99d4adc |
| EN-012 | current | fresh | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, generation.correct, outcome.status |  | 115582cd3f6848c8bba0a69091ad0a72 |
| EN-017 | current | fresh | english | outcome.refusal_reason, outcome.status, refusal.correct_reason, refusal.no_citations, refusal.refused |  | bd50c52e59724aa19e60b8ba3fbf0166 |
| EN-019 | current | fresh | english | generation.confidence_ceiling, generation.partial_marked |  | 611c9d8a2c684713991c3811578228eb |
| EN-023 | current | fresh | english | citation.expected_source_cited, generation.correct |  | 2eff34d9fe2e46bead89bbbb46a07349 |
| TA-002 | current | fresh | tamil | generation.correct, outcome.status |  | 21d7fa60490e49f19ef6a8ce5ac89de4 |
| TA-004 | current | fresh | tamil | generation.correct |  | 2a68984e263842e69c4dea9b1b372465 |
| TA-006 | current | fresh | tamil | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | 8b99ec4dde8744f3925072bd1c6e5b61 |
| TA-007 | current | fresh | tamil | generation.correct, outcome.status |  | b8f0944039bc459db550b749ef7701fb |
| TA-008 | current | fresh | tamil | generation.correct, outcome.status |  | 9066ec58ab8445b29aa34fe32fef4068 |
| MX-005 | current | fresh | mixed | generation.correct, outcome.status, retrieval.relevant_found, retrieval.required_evidence |  | ba117b45685a4824a73d5602a9194e73 |
| EN-004 | cache_off | fresh | english | citation.expected_source_cited, generation.correct |  | ed4027a5a1b64ed8af750341b1125d5e |
| EN-005 | cache_off | fresh | english | generation.correct, outcome.status |  | a6dd0c699da24cc98fcd012bfd67d959 |
| EN-011 | cache_off | fresh | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, outcome.status |  | c4164cf94d0342208936ec2ffd1e4c78 |
| EN-012 | cache_off | fresh | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, generation.correct, outcome.status |  | a20346ec5d934edc98e0c8dcaafdef35 |
| EN-017 | cache_off | fresh | english | outcome.refusal_reason, outcome.status, refusal.correct_reason, refusal.no_citations, refusal.refused |  | d25e48f6b9aa4355ae3aead0b1e85f14 |
| EN-019 | cache_off | fresh | english | generation.confidence_ceiling, generation.partial_marked |  | 61daf1752af543c48403206c35dfdf94 |
| EN-023 | cache_off | fresh | english | citation.expected_source_cited, generation.correct |  | a67fb5b75be8424fa6f47e0972fc6463 |
| TA-002 | cache_off | fresh | tamil | generation.correct, outcome.status |  | c7ce17698bf1417c970f62bf5c9f5b47 |
| TA-004 | cache_off | fresh | tamil | generation.correct |  | 37baa96a515e42e784faa9fc0a8e488f |
| TA-006 | cache_off | fresh | tamil | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | 2fd6ace977e84a5380303f57dc59011a |
| TA-007 | cache_off | fresh | tamil | generation.correct, outcome.status |  | 4eaf0feabc8548e2825222c6e197ba1f |
| TA-008 | cache_off | fresh | tamil | generation.correct, outcome.status |  | 03873d6db54f492e8d222892bd15f52c |
| MX-005 | cache_off | fresh | mixed | generation.correct, outcome.status, retrieval.relevant_found, retrieval.required_evidence |  | 621cacd55d3c442e863a426fbcf867ef |
| EN-004 | cache_on | fresh | english | citation.expected_source_cited, generation.correct |  | 447f8c172bcc4780ba371c4fb3005092 |
| EN-004 | cache_on | repeat | english | citation.expected_source_cited, generation.correct |  | 427771341e1343ad8fea5b37275b00ab |
| EN-005 | cache_on | fresh | english | generation.correct, outcome.status |  | f799b9811c95410ba9f8ef2ebcd6b3f5 |
| EN-005 | cache_on | repeat | english | generation.correct, outcome.status |  | 5b295a0aa0304894be14c7a28d408189 |
| EN-011 | cache_on | fresh | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, outcome.status |  | d22b735e226942b295fb6f73c5553e1a |
| EN-011 | cache_on | repeat | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, outcome.status |  | d0add12d9c0441458f7b2f31a7ab93ea |
| EN-012 | cache_on | fresh | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, generation.correct, outcome.status |  | 7d7899d0f5a04a55b9f76df990500dec |
| EN-012 | cache_on | repeat | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, generation.correct, outcome.status |  | da7c302cb0464d5f8c68f440b9467a9b |
| EN-017 | cache_on | fresh | english | outcome.refusal_reason, outcome.status, refusal.correct_reason, refusal.no_citations, refusal.refused |  | 61cba6dc38b4497c85fde9497bebbb73 |
| EN-017 | cache_on | repeat | english | outcome.refusal_reason, outcome.status, refusal.correct_reason, refusal.no_citations, refusal.refused |  | 4a8eebfe55c944acb6489323f9d53e12 |
| EN-019 | cache_on | fresh | english | generation.confidence_ceiling, generation.partial_marked |  | 3b66922bcf7e4e53a8199178ec207b88 |
| EN-019 | cache_on | repeat | english | generation.confidence_ceiling, generation.partial_marked |  | 95840e3068954799bb9cf75b6f85140f |
| EN-023 | cache_on | fresh | english | citation.expected_source_cited, generation.correct |  | 8a559e7cce584999b9b38c2db4d1df44 |
| EN-023 | cache_on | repeat | english | citation.expected_source_cited, generation.correct |  | c48c06a25c634076b4d31120d169c35f |
| TA-002 | cache_on | fresh | tamil | generation.correct, outcome.status |  | 02bfa89c914d4670b54694c0956fe960 |
| TA-002 | cache_on | repeat | tamil | generation.correct, outcome.status |  | 87c88108720b4ad589944f983c9c96cf |
| TA-004 | cache_on | fresh | tamil | generation.correct |  | 8d3e27079bec44328daa007f51477514 |
| TA-004 | cache_on | repeat | tamil | generation.correct |  | 62f6fedd39a84fdd86c16ff32b0de653 |
| TA-006 | cache_on | fresh | tamil | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | 8c610cb75f874d4ba7713f184ff9367a |
| TA-006 | cache_on | repeat | tamil | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | 4786dcd3bddb4f0b95aaa371e7d1e451 |
| TA-007 | cache_on | fresh | tamil | generation.correct, outcome.status |  | 051b73c422ab462a8eb3b5dce4bc8c76 |
| TA-007 | cache_on | repeat | tamil | generation.correct, outcome.status |  | c8bde881f5944d4b8adf498a66153494 |
| TA-008 | cache_on | fresh | tamil | generation.correct, outcome.status |  | bbfa9a3856c74cf28af4ca7bf5cb7dde |
| TA-008 | cache_on | repeat | tamil | generation.correct, outcome.status |  | 07daec3f7a0c4b598b74f5cb96277b5c |
| MX-005 | cache_on | fresh | mixed | generation.correct, outcome.status, retrieval.relevant_found, retrieval.required_evidence |  | d13f2dddab7a40bab9899fd2b341fc69 |
| MX-005 | cache_on | repeat | mixed | generation.correct, outcome.status, retrieval.relevant_found, retrieval.required_evidence |  | 34887d02490248019c578706b24e7705 |
| EN-004 | a4_model_off | fresh | english | citation.expected_source_cited, generation.correct |  | 95dc2064a39a48168b7a3295855ae04c |
| EN-005 | a4_model_off | fresh | english | generation.correct, outcome.status |  | 38394a1c77ef48e29c2334e35c16b33b |
| EN-011 | a4_model_off | fresh | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, outcome.status |  | 51d988009b544aeab613adf9935f29fd |
| EN-012 | a4_model_off | fresh | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, generation.correct, outcome.status |  | 54c60c88c5b842159988cb3d1a3a17e2 |
| EN-017 | a4_model_off | fresh | english | outcome.refusal_reason, outcome.status, refusal.correct_reason, refusal.no_citations, refusal.refused |  | 43360cc8d77f4ca2bfdcfff7cd973b74 |
| EN-019 | a4_model_off | fresh | english | generation.confidence_ceiling, generation.partial_marked |  | d3a13ad01cf2428b89250b2869075489 |
| EN-023 | a4_model_off | fresh | english | citation.expected_source_cited, generation.correct |  | 89a97921477e4f0d91f3ec75309507b4 |
| TA-002 | a4_model_off | fresh | tamil | generation.correct, outcome.status |  | 8bd7e9722e65490e804fe13b38ef6a31 |
| TA-004 | a4_model_off | fresh | tamil | generation.correct |  | 2d2a931bffaa447fb382bfcb380de7a7 |
| TA-006 | a4_model_off | fresh | tamil | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | 75519a3f01e74f42bf5259f7b57f3e08 |
| TA-007 | a4_model_off | fresh | tamil | generation.correct, outcome.status |  | f99396719ec94377b3dfb58a7053488e |
| TA-008 | a4_model_off | fresh | tamil | generation.correct, outcome.status |  | 3d8e0b10feea4d6cbccd4fa9cb348a63 |
| MX-005 | a4_model_off | fresh | mixed | generation.correct, outcome.status, retrieval.relevant_found, retrieval.required_evidence |  | 4e251c27192c4af9b5adf180cb7f70aa |
| EN-004 | a4_model_on | fresh | english | citation.expected_source_cited, generation.correct |  | 2c7e4a578cf04802a390f0dfe817d2b5 |
| EN-005 | a4_model_on | fresh | english | generation.correct, outcome.status |  | 97097c409d1246c5848f7e714944411d |
| EN-011 | a4_model_on | fresh | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, outcome.status |  | c3c27d5c21e54109bcf9ca0d06b91e85 |
| EN-012 | a4_model_on | fresh | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, generation.correct, outcome.status |  | fa0ab6802ff44ef396d1743a60f3d176 |
| EN-017 | a4_model_on | fresh | english | outcome.refusal_reason, outcome.status, refusal.correct_reason, refusal.no_citations, refusal.refused |  | 944cd1359a9d49e9a6bbfdd859eab462 |
| EN-019 | a4_model_on | fresh | english | generation.confidence_ceiling, generation.partial_marked |  | edb62669c235429594fda51158271b33 |
| EN-023 | a4_model_on | fresh | english | citation.expected_source_cited, generation.correct, retrieval.cross_language_found, retrieval.relevant_found, retrieval.relevant_retrieved, retrieval.required_evidence |  | 2397c4e0c16a4caba47641d5aec8bb4a |
| TA-002 | a4_model_on | fresh | tamil | generation.correct, outcome.status |  | 86bb729172c3421bb3c29c3a52abe88c |
| TA-004 | a4_model_on | fresh | tamil | generation.correct |  | 3fe081b8c4c94501be955515b9984b9a |
| TA-006 | a4_model_on | fresh | tamil | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | 2ed32fcd7adc45788540e65d59404b9b |
| TA-007 | a4_model_on | fresh | tamil | generation.correct, outcome.status |  | b9ffd89bf8224d60ace4cb56488bf222 |
| TA-008 | a4_model_on | fresh | tamil | generation.correct, outcome.status |  | d0ab22a2085a4e4c8da725ad4ded5b59 |
| EN-004 | a5_quality_off | fresh | english | citation.expected_source_cited, generation.correct |  | adcfc44534914febb44a675a4137dfdd |
| EN-005 | a5_quality_off | fresh | english | generation.correct, outcome.status |  | 477b314327ca4abdb62e41e1d831f639 |
| EN-011 | a5_quality_off | fresh | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, outcome.status |  | ec920fe809e646a69b8ccc7f6b1770ec |
| EN-012 | a5_quality_off | fresh | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, generation.correct, outcome.status |  | 4ee6211dc877468ab211065598353d26 |
| EN-017 | a5_quality_off | fresh | english | outcome.refusal_reason, outcome.status, refusal.correct_reason, refusal.no_citations, refusal.refused |  | ebafe4b03f464d36a3d87932bfc54f60 |
| EN-019 | a5_quality_off | fresh | english | generation.confidence_ceiling, generation.partial_marked |  | c3d1bfa5c0c64e36b2e8e4a2deb4c3a5 |
| EN-023 | a5_quality_off | fresh | english | citation.expected_source_cited, generation.correct |  | b2c408b90a354208be905b425623f02b |
| TA-002 | a5_quality_off | fresh | tamil | generation.correct, outcome.status |  | 05dbeadd01e84c629d44aeb0c6f8adb2 |
| TA-004 | a5_quality_off | fresh | tamil | generation.correct |  | e5f7ff2f71a84433aad094c7aa478322 |
| TA-006 | a5_quality_off | fresh | tamil | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | 6b62142284494530962505f464ed4b67 |
| TA-007 | a5_quality_off | fresh | tamil | generation.correct, outcome.status |  | 57a2634dbffc4d6d8b432465b1e283f8 |
| TA-008 | a5_quality_off | fresh | tamil | generation.correct, outcome.status |  | fa2e1f17b6e14e93905353f062229c1d |
| MX-005 | a5_quality_off | fresh | mixed | generation.correct, outcome.status, retrieval.relevant_found, retrieval.required_evidence |  | c78708c832bb43378db13fe01dc44890 |
| EN-004 | a5_quality_on | fresh | english | citation.expected_quotes, generation.correct |  | cf529837b672455e8efd892cf7a42a7c |
| EN-005 | a5_quality_on | fresh | english | generation.correct, outcome.status |  | f66e418221df4f0d9d8e7a76bc642d3c |
| EN-011 | a5_quality_on | fresh | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, outcome.status |  | 570397c587bb483d9daf4b26b2c50601 |
| EN-012 | a5_quality_on | fresh | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, generation.correct, outcome.status |  | 32cc1a9c61054e73b719a307b5d8b658 |
| EN-017 | a5_quality_on | fresh | english | outcome.refusal_reason, outcome.status, refusal.correct_reason, refusal.no_citations, refusal.refused |  | 8f090675b57b46ec96bea8a0a3d63bc1 |
| EN-019 | a5_quality_on | fresh | english | generation.confidence_ceiling, generation.partial_marked |  | d000c8a017a643a7a7e91fdaff02d75d |
| EN-023 | a5_quality_on | fresh | english | citation.expected_source_cited, generation.correct, retrieval.cross_language_found, retrieval.relevant_found, retrieval.relevant_retrieved, retrieval.required_evidence |  | d540c4861c694e8492f5e3e5931c7469 |
| TA-002 | a5_quality_on | fresh | tamil | generation.correct, outcome.status |  | 44c146f79b9f440da996164d67d13f84 |
| TA-004 | a5_quality_on | fresh | tamil | generation.correct |  | c1b606d9ba7c4ece8a199c0751240b80 |
| TA-006 | a5_quality_on | fresh | tamil | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | 65816884c978483bb246b178a2b02f13 |
| TA-007 | a5_quality_on | fresh | tamil | generation.correct, outcome.status |  | 2b86816942f74c37abdde0373d19c0e0 |
| TA-008 | a5_quality_on | fresh | tamil | generation.correct, outcome.status |  | 8f6e6d1dadd74ebfa85266e170225348 |
| MX-005 | a5_quality_on | fresh | mixed | generation.correct, outcome.status, retrieval.relevant_found, retrieval.required_evidence |  | 07a8bc0cafba4131986f7f3e15381a35 |

