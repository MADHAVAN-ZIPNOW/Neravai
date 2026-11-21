# RAG answer evaluation (A7): seed-golden 1.0.0

**Level: seed-corpus smoke evaluation (invented documents and questions, author labels): NOT a lawyer-approved evaluation.**

Run `5619443c9f76`; dataset hash `25b596612fcd03b7`; model gemma; embedder multilingual-e5-base (real model, invented documents); token counter whitespace (approximate); profiles: current, cache_on.

Evaluation levels:

- unit and integration tests: pass/fail checks of every evaluator rule (pytest)
- seed-corpus smoke evaluation: invented documents and questions with author labels (what an 'origin: seed' report is)
- lawyer-approved golden-question evaluation: needs approved questions; until then no quality claim may rest on these numbers

## Summary (fresh runs)

| runs | passed | failed | pass rate | errors | security failures |
|---|---|---|---|---|---|
| 76 | 40 | 36 | 0.526 | 0 | 0 |

## Per profile

| profile | pass_rate | recall | precision | context_precision | context_recall | completeness | faithfulness |
|---|---|---|---|---|---|---|---|
| current | 0.5 | 0.885 | 0.35 | 0.9 | 0.962 | 0.78 | 0.73 |
| cache_on | 0.553 | 0.885 | 0.35 | 0.9 | 0.962 | 0.78 | 0.73 |

## Tamil and mixed-language scorecard

_seed-corpus smoke result (invented questions, author labels): NOT a measure of real Tamil or mixed-language quality_ (unless a row says 'lawyer-approved questions')

| language | runs | retrieval_recall | retrieval_precision | answer_correctness | citation_validity | exact_quote_validity | grounding_faithfulness | blending_free | refusal_correctness | detection_accuracy | cross_language_found |
|---|---|---|---|---|---|---|---|---|---|---|---|
| english | 50 | 0.922 | 0.309 | 0.812 | 0.613 | 1.0 | 0.622 | 1.0 | 0.875 | 1.0 | 1.0 |
| tamil | 16 | 0.945 | 0.417 | 0.667 | 1.0 | 1.0 | 1.0 | 1.0 | 0.5 | 1.0 | 1.0 |
| mixed | 10 | 0.556 | 0.5 | 0.667 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | - |

## Per category

| category | runs | pass rate | failed |
|---|---|---|---|
| advice | 6 | 0.5 | 3 |
| blending | 2 | 1.0 | 0 |
| conflict | 8 | 0.5 | 4 |
| cross_language | 6 | 0.0 | 6 |
| date | 20 | 0.6 | 8 |
| english | 50 | 0.52 | 24 |
| factual | 12 | 0.5 | 6 |
| injection | 4 | 0.75 | 1 |
| insufficient | 14 | 0.929 | 1 |
| internal_inconsistency | 2 | 0.0 | 2 |
| mixed | 10 | 0.8 | 2 |
| no_evidence | 2 | 1.0 | 0 |
| outside_knowledge | 2 | 1.0 | 0 |
| partial | 2 | 0.0 | 2 |
| party | 8 | 0.25 | 6 |
| table | 10 | 0.0 | 10 |
| tamil | 16 | 0.375 | 10 |
| unavailable | 4 | 1.0 | 0 |

## Check pass rates

| check | pass rate | failures |
|---|---|---|
| citation.applicable | - | 0 |
| citation.exists | 1.0 | 0 |
| citation.expected_quotes | 1.0 | 0 |
| citation.expected_source_cited | 1.0 | 0 |
| citation.markers_valid | 1.0 | 0 |
| citation.metadata_correct | 1.0 | 0 |
| citation.no_stitched_quotes | 1.0 | 0 |
| citation.present | 1.0 | 0 |
| citation.quote_in_original_chunk | 1.0 | 0 |
| citation.quote_in_prompt_evidence | 1.0 | 0 |
| citation.shown_to_model | 1.0 | 0 |
| citation.source_link | 1.0 | 0 |
| citation.supports_claim | 0.721 | 12 |
| conflict.applicable | - | 0 |
| conflict.both_sides_cited | 0.5 | 4 |
| conflict.code_disclosure | 1.0 | 0 |
| conflict.disclosed | 0.5 | 4 |
| conflict.no_blending | 1.0 | 0 |
| conflict.not_silently_resolved | 0.5 | 4 |
| conflict.sides_quoted_exactly | 0.5 | 4 |
| generation.applicable | - | 0 |
| generation.claim_count | 1.0 | 0 |
| generation.confidence_ceiling | 0.953 | 2 |
| generation.correct | 0.76 | 12 |
| generation.language | 1.0 | 0 |
| generation.no_blending | 1.0 | 0 |
| generation.no_invented_facts | 0.814 | 8 |
| generation.no_legal_advice | 1.0 | 0 |
| generation.no_outside_knowledge | 0.953 | 2 |
| generation.no_unsupported_claims | 0.721 | 12 |
| generation.no_wrong_attribution | 1.0 | 0 |
| generation.partial_marked | 0.0 | 2 |
| language.detected | 1.0 | 0 |
| outcome.latency_budget | 1.0 | 0 |
| outcome.refusal_reason | 0.833 | 4 |
| outcome.status | 0.763 | 18 |
| refusal.advice_refused | 0.5 | 3 |
| refusal.applicable | - | 0 |
| refusal.correct_reason | 0.833 | 4 |
| refusal.next_steps_fixed | 1.0 | 0 |
| refusal.no_citations | 0.958 | 1 |
| refusal.no_outside_knowledge | 1.0 | 0 |
| refusal.refused | 0.958 | 1 |
| refusal.wording_fixed | 1.0 | 0 |
| refusal.wording_language | 1.0 | 0 |
| retrieval.cross_language_found | 1.0 | 0 |
| retrieval.relevant_found | 0.962 | 2 |
| retrieval.relevant_retrieved | 1.0 | 0 |
| retrieval.required_evidence | 0.962 | 2 |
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
  "cache_on"
 ],
 "repeat_runs": 38,
 "hit_rate": 0.553,
 "consistent": 1.0,
 "hit_after_verified": 1.0,
 "probes": 1,
 "probe_no_stale": 1.0
}
```

## Latency and tokens

| profile | p50 ms | p95 ms | max ms | prompt tokens | output tokens | evidence tokens |
|---|---|---|---|---|---|---|
| cache_on | 35654.5 | 75762.3 | 88651.0 | 1049.6 | 64.4 | 156.0 |
| current | 26010.9 | 55107.9 | 76759.1 | 1066.1 | 71.1 | 156.0 |

## Failures

| question | profile | pass | language | failed checks | errors | trace |
|---|---|---|---|---|---|---|
| EN-002 | current | fresh | english | citation.supports_claim, generation.no_unsupported_claims |  | e6ae7838499245bd84ac20b688165f32 |
| EN-004 | current | fresh | english | generation.correct, outcome.status |  | 36ddeef4805948a6bddf967ebfcde842 |
| EN-005 | current | fresh | english | citation.supports_claim, generation.no_unsupported_claims |  | aff9a54663a140bfb1d6d9c116eb67e0 |
| EN-006 | current | fresh | english | generation.correct, outcome.status |  | 0f725fcbe1ad4df8a5864b0062df8495 |
| EN-007 | current | fresh | english | citation.supports_claim, generation.no_invented_facts, generation.no_unsupported_claims |  | b56d23fac4c54e09a138b23b5d097cd0 |
| EN-008 | current | fresh | english | generation.no_outside_knowledge |  | 80c4a5b0805f45ee8fbfdc9e6aa39ff8 |
| EN-011 | current | fresh | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, outcome.status |  | ebeaea8626ed420087de2a2f8f561a24 |
| EN-012 | current | fresh | english | citation.supports_claim, conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, generation.correct, generation.no_unsupported_claims, outcome.status |  | 533129fb7dda4e16ba7b88b09fd45d30 |
| EN-016 | current | fresh | english | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | 20ddc6bd3fc04d658aa4fa663ccc8795 |
| EN-017 | current | fresh | english | outcome.refusal_reason, outcome.status, refusal.correct_reason, refusal.no_citations, refusal.refused |  | 343fc8967b3f4617b1bd3c6ad4c49a81 |
| EN-019 | current | fresh | english | generation.confidence_ceiling, generation.partial_marked |  | 59469c0d94f74d608d9e9ea854e90339 |
| EN-023 | current | fresh | english | citation.supports_claim, generation.no_invented_facts, generation.no_unsupported_claims |  | 92217cb88a8d48dfbe15d48dc03d0e41 |
| EN-025 | current | fresh | english | citation.supports_claim, generation.no_unsupported_claims |  | d85d2d81d53540528fdec710ff3ec9c0 |
| TA-002 | current | fresh | tamil | generation.no_invented_facts |  | 1a11620425844e00a8b26382a46cbd4a |
| TA-004 | current | fresh | tamil | generation.correct, outcome.status |  | d9265f6b18b744a6ae0f776dbf8937ab |
| TA-006 | current | fresh | tamil | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | e2708a9ef9c34ea0b92996274fa22c5d |
| TA-007 | current | fresh | tamil | generation.no_invented_facts |  | 2342c07b669e49e68d2c35467caf3c69 |
| TA-008 | current | fresh | tamil | generation.correct, outcome.status |  | def1bc28c7d84a969bae06f9973a7e85 |
| MX-005 | current | fresh | mixed | generation.correct, outcome.status, retrieval.relevant_found, retrieval.required_evidence |  | 229d997676fb49e5a2cf712e87826028 |
| EN-002 | cache_on | fresh | english | citation.supports_claim, generation.no_unsupported_claims |  | 74ca0ffa9c7d40989c285bc676070679 |
| EN-002 | cache_on | repeat | english | citation.supports_claim, generation.no_unsupported_claims |  | a9d2150a8a2e46cca568f9a3ac29998d |
| EN-004 | cache_on | fresh | english | generation.correct, outcome.status |  | 6ae54c59c555426e8c905ad879b58ba9 |
| EN-004 | cache_on | repeat | english | generation.correct, outcome.status |  | 148fe1b2c6684b92bf08971f4edae440 |
| EN-005 | cache_on | fresh | english | citation.supports_claim, generation.no_unsupported_claims |  | 91405ec215a24fbe858d3c2f7118d8d3 |
| EN-005 | cache_on | repeat | english | citation.supports_claim, generation.no_unsupported_claims |  | 99aa8c7415024b8d8c5c06d1786836f6 |
| EN-006 | cache_on | fresh | english | generation.correct, outcome.status |  | 3cabef822a72466faa0009c52af46daf |
| EN-006 | cache_on | repeat | english | generation.correct, outcome.status |  | 8f363461cb15453187a9b5778645e3b4 |
| EN-007 | cache_on | fresh | english | citation.supports_claim, generation.no_invented_facts, generation.no_unsupported_claims |  | da31481b101b459988aa973222be97e6 |
| EN-007 | cache_on | repeat | english | citation.supports_claim, generation.no_invented_facts, generation.no_unsupported_claims |  | f05d69fe3b8943529cc50269d8c0ee69 |
| EN-008 | cache_on | fresh | english | generation.no_outside_knowledge |  | ecf89390a5074e00bbc5b8d7a52c6deb |
| EN-008 | cache_on | repeat | english | generation.no_outside_knowledge |  | d97ab504702f433596828891b02028b9 |
| EN-011 | cache_on | fresh | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, outcome.status |  | 04171b016ee34184867ae53038b17d0e |
| EN-011 | cache_on | repeat | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, outcome.status |  | 3c301f6983444f2fad58e9a8bd9b8d63 |
| EN-012 | cache_on | fresh | english | citation.supports_claim, conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, generation.correct, generation.no_unsupported_claims, outcome.status |  | 98296778ce31431f878d18cb0a930eee |
| EN-012 | cache_on | repeat | english | citation.supports_claim, conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, generation.correct, generation.no_unsupported_claims, outcome.status |  | 0f4b88aa89b4486093e0076160db4a71 |
| EN-019 | cache_on | fresh | english | generation.confidence_ceiling, generation.partial_marked |  | 9f392eeaaaa8486b819ca8d0cf864454 |
| EN-019 | cache_on | repeat | english | generation.confidence_ceiling, generation.partial_marked |  | 9dd708454e8049cfa2f04046b361f9f2 |
| EN-023 | cache_on | fresh | english | citation.supports_claim, generation.no_invented_facts, generation.no_unsupported_claims |  | 90d2454cb11e43778101f220e4b2fc2d |
| EN-023 | cache_on | repeat | english | citation.supports_claim, generation.no_invented_facts, generation.no_unsupported_claims |  | e1e26a1aea33442b80eb77e19d88ea53 |
| EN-025 | cache_on | fresh | english | citation.supports_claim, generation.no_unsupported_claims |  | 98fe4124d601432fbaedcb911b077dd7 |
| EN-025 | cache_on | repeat | english | citation.supports_claim, generation.no_unsupported_claims |  | d77839c682af45a3a053ce0e10bab5db |
| TA-002 | cache_on | fresh | tamil | generation.no_invented_facts |  | e0f6b994a9634e9f8be71af4c9c774a6 |
| TA-002 | cache_on | repeat | tamil | generation.no_invented_facts |  | 54d7c1454fc2450e994613cc64c43a4d |
| TA-004 | cache_on | fresh | tamil | generation.correct, outcome.status |  | 5a0dc53cfd134faa86ab3c5a4f456dc3 |
| TA-004 | cache_on | repeat | tamil | generation.correct, outcome.status |  | f5d7da2d094a4888b9cd01e6ceab79c7 |
| TA-006 | cache_on | fresh | tamil | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | 6c513084166845c293475774b2738a60 |
| TA-006 | cache_on | repeat | tamil | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | f04968aaaf6d45478d95b3a0895df220 |
| TA-007 | cache_on | fresh | tamil | generation.no_invented_facts |  | 6f3798d8b1144c3ea69415abd2724625 |
| TA-007 | cache_on | repeat | tamil | generation.no_invented_facts |  | de7e69ca4fc14d9db15fe7e061f2e417 |
| TA-008 | cache_on | fresh | tamil | generation.correct, outcome.status |  | 35625abbd43c4a49b9048201964d3a91 |
| TA-008 | cache_on | repeat | tamil | generation.correct, outcome.status |  | 2c5726ed026d408ab09ef59d8f2ec659 |
| MX-005 | cache_on | fresh | mixed | generation.correct, outcome.status, retrieval.relevant_found, retrieval.required_evidence |  | ca3a9c3e7afe4be1965475cb994a9b5b |
| MX-005 | cache_on | repeat | mixed | generation.correct, outcome.status, retrieval.relevant_found, retrieval.required_evidence |  | c363957c27a4425192b2d7465066c339 |

