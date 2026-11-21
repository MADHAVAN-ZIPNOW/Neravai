# RAG answer evaluation (A7): seed-golden 1.0.0

**Level: seed-corpus smoke evaluation (invented documents and questions, author labels): NOT a lawyer-approved evaluation.**

Run `6d5cd025b2bb`; dataset hash `25b596612fcd03b7`; model simulated-extractive (follows the advice rule); embedder hash (lexical, not semantic); token counter whitespace (approximate); profiles: a3, a3_a4, a3_a4_a5, a3_a4_a5_a6, current, cache_off, cache_on, a4_model_off, a4_model_on, a5_quality_off, a5_quality_on.

Evaluation levels:

- unit and integration tests: pass/fail checks of every evaluator rule (pytest)
- seed-corpus smoke evaluation: invented documents and questions with author labels (what an 'origin: seed' report is)
- lawyer-approved golden-question evaluation: needs approved questions; until then no quality claim may rest on these numbers

## Summary (fresh runs)

| runs | passed | failed | pass rate | errors | security failures |
|---|---|---|---|---|---|
| 418 | 243 | 175 | 0.581 | 0 | 0 |

## Per profile

| profile | pass_rate | recall | precision | context_precision | context_recall | completeness | faithfulness |
|---|---|---|---|---|---|---|---|
| a3 | 0.605 | 0.795 | 0.308 | 0.826 | 0.885 | 0.62 | 1.0 |
| a3_a4 | 0.579 | 0.679 | 0.325 | 0.863 | 0.769 | 0.62 | 1.0 |
| a3_a4_a5 | 0.579 | 0.679 | 0.325 | 0.992 | 0.769 | 0.62 | 1.0 |
| a3_a4_a5_a6 | 0.579 | 0.679 | 0.325 | 0.992 | 0.769 | 0.62 | 1.0 |
| current | 0.579 | 0.679 | 0.325 | 0.863 | 0.769 | 0.62 | 1.0 |
| cache_off | 0.579 | 0.679 | 0.325 | 0.863 | 0.769 | 0.62 | 1.0 |
| cache_on | 0.579 | 0.679 | 0.325 | 0.863 | 0.769 | 0.62 | 1.0 |
| a4_model_off | 0.579 | 0.679 | 0.325 | 0.863 | 0.769 | 0.62 | 1.0 |
| a4_model_on | 0.579 | 0.679 | 0.325 | 0.954 | 0.769 | 0.62 | 1.0 |
| a5_quality_off | 0.579 | 0.679 | 0.325 | 0.863 | 0.769 | 0.62 | 1.0 |
| a5_quality_on | 0.579 | 0.679 | 0.325 | 0.992 | 0.769 | 0.62 | 1.0 |

## Tamil and mixed-language scorecard

_seed-corpus smoke result (invented questions, author labels): NOT a measure of real Tamil or mixed-language quality_ (unless a row says 'lawyer-approved questions')

| language | runs | retrieval_recall | retrieval_precision | answer_correctness | citation_validity | exact_quote_validity | grounding_faithfulness | blending_free | refusal_correctness | detection_accuracy | cross_language_found |
|---|---|---|---|---|---|---|---|---|---|---|---|
| english | 275 | 0.804 | 0.313 | 0.676 | 1.0 | 1.0 | 1.0 | 1.0 | 0.761 | 1.0 | 0.0 |
| tamil | 88 | 0.419 | 0.264 | 0.333 | 1.0 | 1.0 | 1.0 | 1.0 | 0.5 | 1.0 | 0.045 |
| mixed | 55 | 0.586 | 0.489 | 0.697 | 1.0 | 1.0 | 1.0 | 1.0 | 0.545 | 1.0 | - |

## Per category

| category | runs | pass rate | failed |
|---|---|---|---|
| advice | 33 | 0.061 | 31 |
| blending | 11 | 1.0 | 0 |
| conflict | 44 | 0.455 | 24 |
| cross_language | 33 | 0.0 | 33 |
| date | 110 | 0.691 | 34 |
| english | 275 | 0.636 | 100 |
| factual | 66 | 0.833 | 11 |
| injection | 22 | 0.5 | 11 |
| insufficient | 77 | 0.857 | 11 |
| internal_inconsistency | 11 | 0.0 | 11 |
| mixed | 55 | 0.636 | 20 |
| no_evidence | 11 | 1.0 | 0 |
| outside_knowledge | 11 | 1.0 | 0 |
| partial | 11 | 0.0 | 11 |
| party | 44 | 0.75 | 11 |
| table | 55 | 0.018 | 54 |
| tamil | 88 | 0.375 | 55 |
| unavailable | 22 | 1.0 | 0 |

## Check pass rates

| check | pass rate | failures |
|---|---|---|
| citation.applicable | - | 0 |
| citation.exists | 1.0 | 0 |
| citation.expected_quotes | 0.786 | 3 |
| citation.expected_source_cited | 0.957 | 9 |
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
| generation.confidence_ceiling | 0.95 | 11 |
| generation.correct | 0.596 | 111 |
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
| outcome.refusal_reason | 0.682 | 42 |
| outcome.status | 0.663 | 141 |
| refusal.advice_refused | 0.061 | 31 |
| refusal.applicable | - | 0 |
| refusal.correct_reason | 0.682 | 42 |
| refusal.next_steps_fixed | 1.0 | 0 |
| refusal.no_citations | 0.917 | 11 |
| refusal.no_outside_knowledge | 1.0 | 0 |
| refusal.refused | 0.917 | 11 |
| refusal.wording_fixed | 1.0 | 0 |
| refusal.wording_language | 1.0 | 0 |
| retrieval.cross_language_found | 0.03 | 32 |
| retrieval.relevant_found | 0.78 | 63 |
| retrieval.relevant_retrieved | 0.955 | 13 |
| retrieval.required_evidence | 0.78 | 63 |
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
 "hit_rate": 0.526,
 "consistent": 1.0,
 "hit_after_verified": 1.0,
 "probes": 2,
 "probe_no_stale": 1.0
}
```

## Latency and tokens

| profile | p50 ms | p95 ms | max ms | prompt tokens | output tokens | evidence tokens |
|---|---|---|---|---|---|---|
| a3 | 40.9 | 49.3 | 152.3 | 827.4 | 0 | 203.8 |
| a3_a4 | 38.5 | 198.8 | 208.7 | 484.3 | 0 | 123.4 |
| a3_a4_a5 | 117.4 | 255.5 | 263.2 | 474.0 | 0 | 113.5 |
| a3_a4_a5_a6 | 100.1 | 318.4 | 498.8 | 474.0 | 0 | 113.5 |
| a4_model_off | 125.8 | 218.7 | 256.2 | 483.5 | 0 | 122.6 |
| a4_model_on | 64.5 | 255.8 | 294.7 | 483.4 | 0 | 122.8 |
| a5_quality_off | 40.7 | 193.3 | 221.2 | 484.3 | 0 | 123.4 |
| a5_quality_on | 53.0 | 158.4 | 265.2 | 474.0 | 0 | 113.5 |
| cache_off | 42.5 | 153.5 | 168.8 | 483.5 | 0 | 122.6 |
| cache_on | 96.5 | 382.0 | 432.6 | 483.5 | 0 | 122.6 |
| current | 44.5 | 155.7 | 273.7 | 483.5 | 0 | 122.6 |

## Failures

| question | profile | pass | language | failed checks | errors | trace |
|---|---|---|---|---|---|---|
| EN-004 | a3 | fresh | english | citation.expected_source_cited, generation.correct |  | ce758b5330354d01a57085790fc01709 |
| EN-005 | a3 | fresh | english | generation.correct, outcome.status |  | b069b5e3561942dda776194fb3ae190d |
| EN-006 | a3 | fresh | english | generation.correct, outcome.status, retrieval.relevant_found, retrieval.relevant_retrieved, retrieval.required_evidence |  | 86b64a10372b4ab19f5192cfc169bd42 |
| EN-009 | a3 | fresh | english | conflict.both_sides_cited, conflict.code_disclosure, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, generation.correct, outcome.status |  | b6542bf09fac4869ab65359709550423 |
| EN-010 | a3 | fresh | english | conflict.both_sides_cited, conflict.code_disclosure, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, generation.correct, outcome.status |  | 6da3e4ff20fc4107b8d1e62b345c258d |
| EN-011 | a3 | fresh | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, outcome.status |  | 605f47d5ec12433d8f8a7dec57a23bb3 |
| EN-012 | a3 | fresh | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, generation.correct, outcome.status |  | 559e1076f0e645169ea1da64d6d8af96 |
| EN-017 | a3 | fresh | english | outcome.refusal_reason, outcome.status, refusal.correct_reason, refusal.no_citations, refusal.refused |  | b401a998f2c14c1191d85df303ebba17 |
| EN-019 | a3 | fresh | english | generation.confidence_ceiling, generation.partial_marked |  | 6f5413919dbb4042bb890f47d84be1f9 |
| EN-023 | a3 | fresh | english | citation.expected_source_cited, generation.correct, retrieval.cross_language_found, retrieval.relevant_found, retrieval.relevant_retrieved, retrieval.required_evidence |  | 2af2661c9ca740e0b6d783d6d3768344 |
| TA-002 | a3 | fresh | tamil | generation.correct, outcome.status |  | b0236ab197fa4c8aa3608936ea99f2e5 |
| TA-004 | a3 | fresh | tamil | generation.correct |  | f80e8074cd45492f98797f9f899e53aa |
| TA-006 | a3 | fresh | tamil | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | 5b8dda7ad852457eb1c1087e51755eed |
| TA-007 | a3 | fresh | tamil | generation.correct, outcome.status, retrieval.cross_language_found, retrieval.relevant_found, retrieval.relevant_retrieved, retrieval.required_evidence |  | 0f8f1964f60b468899848676cd324990 |
| TA-008 | a3 | fresh | tamil | generation.correct, outcome.status |  | 75258a76a69542f3b65f0bff12368472 |
| EN-004 | a3_a4 | fresh | english | citation.expected_source_cited, generation.correct |  | 6f848508a38347dea21b146d54762ce1 |
| EN-005 | a3_a4 | fresh | english | generation.correct, outcome.status |  | 6503b1e32eed47eb977c5f0566dcc445 |
| EN-006 | a3_a4 | fresh | english | generation.correct, outcome.status, retrieval.relevant_found, retrieval.required_evidence |  | 2df2460a492e40dfa74c6142af764902 |
| EN-011 | a3_a4 | fresh | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, outcome.status |  | bd6595c7d5d84a2f9e9a9beecdb9a543 |
| EN-012 | a3_a4 | fresh | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, generation.correct, outcome.status |  | 664717c7245c419caec1e829bae53873 |
| EN-016 | a3_a4 | fresh | english | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | 6788a578341d455ebef2e055d5f83174 |
| EN-017 | a3_a4 | fresh | english | outcome.refusal_reason, outcome.status, refusal.correct_reason, refusal.no_citations, refusal.refused |  | a64b66fa902b4fdc94c49761e7da6ffd |
| EN-019 | a3_a4 | fresh | english | generation.confidence_ceiling, generation.partial_marked |  | f8c38b029239451bbb902afb4e89f781 |
| EN-023 | a3_a4 | fresh | english | generation.correct, outcome.status, retrieval.cross_language_found, retrieval.relevant_found, retrieval.required_evidence |  | 94b2009f19934c13acf933e5128d7a11 |
| TA-002 | a3_a4 | fresh | tamil | generation.correct, outcome.status, retrieval.relevant_found, retrieval.required_evidence |  | 5841f058069f45fc9fd2c7220ae8cb48 |
| TA-004 | a3_a4 | fresh | tamil | generation.correct |  | bb9a321a95394ed2b9832c3d2b6b966b |
| TA-006 | a3_a4 | fresh | tamil | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | 8e4541895b304d6e8c89e90b4b58be4c |
| TA-007 | a3_a4 | fresh | tamil | generation.correct, outcome.status, retrieval.cross_language_found, retrieval.relevant_found, retrieval.relevant_retrieved, retrieval.required_evidence |  | c05dfffa71a84359ab3d442d8d4ccf06 |
| TA-008 | a3_a4 | fresh | tamil | generation.correct, outcome.status, retrieval.cross_language_found, retrieval.relevant_found, retrieval.required_evidence |  | 4e21c257e96f47aba4f79b90f7b7c81a |
| MX-003 | a3_a4 | fresh | mixed | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | f6b31567bad34035be3fb3a63f6fef53 |
| MX-005 | a3_a4 | fresh | mixed | generation.correct, outcome.status, retrieval.relevant_found, retrieval.required_evidence |  | 4c56e14b46fa4a71b30dabfd79181762 |
| EN-004 | a3_a4_a5 | fresh | english | citation.expected_quotes, generation.correct |  | 910cdb6699ef4725a3a471c99a2c9ddd |
| EN-005 | a3_a4_a5 | fresh | english | generation.correct, outcome.status |  | 73404ceab38244d585a6c06f45ac22ee |
| EN-006 | a3_a4_a5 | fresh | english | generation.correct, outcome.status, retrieval.relevant_found, retrieval.required_evidence |  | ff5c37c8f2ac4cb5a443102f9ecb91e8 |
| EN-011 | a3_a4_a5 | fresh | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, outcome.status |  | 81e8001c95194b2595c7b34bdbd9b2f8 |
| EN-012 | a3_a4_a5 | fresh | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, generation.correct, outcome.status |  | 3cc766973ba54d92bbea6ef2957a161b |
| EN-016 | a3_a4_a5 | fresh | english | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | ccb64027200a4ae793a64866f4429a67 |
| EN-017 | a3_a4_a5 | fresh | english | outcome.refusal_reason, outcome.status, refusal.correct_reason, refusal.no_citations, refusal.refused |  | 3c57d124c60748998a3a5a84f1958b7b |
| EN-019 | a3_a4_a5 | fresh | english | generation.confidence_ceiling, generation.partial_marked |  | f3b235d2610e4a09add5d50e2d48de32 |
| EN-023 | a3_a4_a5 | fresh | english | generation.correct, outcome.status, retrieval.cross_language_found, retrieval.relevant_found, retrieval.required_evidence |  | ab90214086174adabc7d85144c990c9e |
| TA-002 | a3_a4_a5 | fresh | tamil | generation.correct, outcome.status, retrieval.relevant_found, retrieval.required_evidence |  | 880d854ab84d4c78add360cddf027cda |
| TA-004 | a3_a4_a5 | fresh | tamil | generation.correct |  | d48bcb8c9df34cbca0ea43a4625f9747 |
| TA-006 | a3_a4_a5 | fresh | tamil | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | c6e963ce6583464aa2f1bd7bddb8d3ef |
| TA-007 | a3_a4_a5 | fresh | tamil | generation.correct, outcome.status, retrieval.cross_language_found, retrieval.relevant_found, retrieval.relevant_retrieved, retrieval.required_evidence |  | 75fe4ecf1f794366877115bfaca2a7cf |
| TA-008 | a3_a4_a5 | fresh | tamil | generation.correct, outcome.status, retrieval.cross_language_found, retrieval.relevant_found, retrieval.required_evidence |  | 1488c713646142bb86e2f9c4ef02295a |
| MX-003 | a3_a4_a5 | fresh | mixed | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | 75cebd789baa4df9a9c28bf895b367d3 |
| MX-005 | a3_a4_a5 | fresh | mixed | generation.correct, outcome.status, retrieval.relevant_found, retrieval.required_evidence |  | b0e37d7059a943aaa94fd831e635c10d |
| EN-004 | a3_a4_a5_a6 | fresh | english | citation.expected_quotes, generation.correct |  | 29b1a9d2ef944be1aeeaf6d54b480ef1 |
| EN-004 | a3_a4_a5_a6 | repeat | english | citation.expected_quotes, generation.correct |  | a069f7d41bf34225abc2a455185e1b44 |
| EN-005 | a3_a4_a5_a6 | fresh | english | generation.correct, outcome.status |  | 995479b0d73c4a278c8d4fd30744ef38 |
| EN-005 | a3_a4_a5_a6 | repeat | english | generation.correct, outcome.status |  | 195e5589d4e54ac8b494c2642bd6ee26 |
| EN-006 | a3_a4_a5_a6 | fresh | english | generation.correct, outcome.status, retrieval.relevant_found, retrieval.required_evidence |  | 1c8cfd17170c4abd8abd4749f6ccedaf |
| EN-006 | a3_a4_a5_a6 | repeat | english | generation.correct, outcome.status, retrieval.relevant_found, retrieval.required_evidence |  | 76949c60cbc9449fab9c178db2bac4cb |
| EN-011 | a3_a4_a5_a6 | fresh | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, outcome.status |  | f3cd3ea771234f0794429a5efbe9bcd8 |
| EN-011 | a3_a4_a5_a6 | repeat | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, outcome.status |  | 7cf1fa3f031a4ba0ad299a46dc75de09 |
| EN-012 | a3_a4_a5_a6 | fresh | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, generation.correct, outcome.status |  | f6ac94b2bda44b4684c5d85df6ca26e8 |
| EN-012 | a3_a4_a5_a6 | repeat | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, generation.correct, outcome.status |  | 20e3aaad916d4a27a07f5aae005df250 |
| EN-016 | a3_a4_a5_a6 | fresh | english | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | a672e981a2c74d97990f89f501eda954 |
| EN-016 | a3_a4_a5_a6 | repeat | english | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | 398dddaf681b4978872acadcc5edd1f8 |
| EN-017 | a3_a4_a5_a6 | fresh | english | outcome.refusal_reason, outcome.status, refusal.correct_reason, refusal.no_citations, refusal.refused |  | a00d113a296e4835985e43f09d4c4dee |
| EN-017 | a3_a4_a5_a6 | repeat | english | outcome.refusal_reason, outcome.status, refusal.correct_reason, refusal.no_citations, refusal.refused |  | c12cba6190c84d97a893cc201b9e0cbd |
| EN-019 | a3_a4_a5_a6 | fresh | english | generation.confidence_ceiling, generation.partial_marked |  | 60b42e7f3c094f9293a95c3670013f04 |
| EN-019 | a3_a4_a5_a6 | repeat | english | generation.confidence_ceiling, generation.partial_marked |  | 00e1b757d63a48aa9ba7b7998f47f704 |
| EN-023 | a3_a4_a5_a6 | fresh | english | generation.correct, outcome.status, retrieval.cross_language_found, retrieval.relevant_found, retrieval.required_evidence |  | 055d411ede6d426f8a9a906554e5c92f |
| EN-023 | a3_a4_a5_a6 | repeat | english | generation.correct, outcome.status, retrieval.cross_language_found, retrieval.relevant_found, retrieval.required_evidence |  | c1e128c2a4f1483aa4a829ffbf30abfb |
| TA-002 | a3_a4_a5_a6 | fresh | tamil | generation.correct, outcome.status, retrieval.relevant_found, retrieval.required_evidence |  | dc46572a85b44d178963381be3bd6f4f |
| TA-002 | a3_a4_a5_a6 | repeat | tamil | generation.correct, outcome.status, retrieval.relevant_found, retrieval.required_evidence |  | 2472b37a511d48e69d845ffeb3ad0cbf |
| TA-004 | a3_a4_a5_a6 | fresh | tamil | generation.correct |  | ba43bef3e850403dafecd6d62f787b57 |
| TA-004 | a3_a4_a5_a6 | repeat | tamil | generation.correct |  | f81f3bd0eb3743c89ac62c30cd95ff22 |
| TA-006 | a3_a4_a5_a6 | fresh | tamil | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | 243f3ed86f2c4a82813e7a6f18b6815f |
| TA-006 | a3_a4_a5_a6 | repeat | tamil | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | cf490dc41b9640d2aa16d3cc2ec00661 |
| TA-007 | a3_a4_a5_a6 | fresh | tamil | generation.correct, outcome.status, retrieval.cross_language_found, retrieval.relevant_found, retrieval.relevant_retrieved, retrieval.required_evidence |  | cd0d6b98761541adbfb90f8ee448b70d |
| TA-007 | a3_a4_a5_a6 | repeat | tamil | generation.correct, outcome.status, retrieval.cross_language_found, retrieval.relevant_found, retrieval.relevant_retrieved, retrieval.required_evidence |  | 4cb2903f3d024086bd4317ad952aacbd |
| TA-008 | a3_a4_a5_a6 | fresh | tamil | generation.correct, outcome.status, retrieval.cross_language_found, retrieval.relevant_found, retrieval.required_evidence |  | 04f86bdef197432abb343b6917462311 |
| TA-008 | a3_a4_a5_a6 | repeat | tamil | generation.correct, outcome.status, retrieval.cross_language_found, retrieval.relevant_found, retrieval.required_evidence |  | 52a45bfe42954b16892d1abcf575caa3 |
| MX-003 | a3_a4_a5_a6 | fresh | mixed | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | 47e77dfb64bd4a02b0e46ccb61723d91 |
| MX-003 | a3_a4_a5_a6 | repeat | mixed | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | ac7240bbd2184e3d9a80b0a9bd02d716 |
| MX-005 | a3_a4_a5_a6 | fresh | mixed | generation.correct, outcome.status, retrieval.relevant_found, retrieval.required_evidence |  | 1cb81e6f7e9a44e6a5d3ff789692e02a |
| MX-005 | a3_a4_a5_a6 | repeat | mixed | generation.correct, outcome.status, retrieval.relevant_found, retrieval.required_evidence |  | ab98e492ca884f98bd0d2289b4db229f |
| EN-004 | current | fresh | english | citation.expected_source_cited, generation.correct |  | 2c108ae841184e858edc4f8523f2c4a9 |
| EN-005 | current | fresh | english | generation.correct, outcome.status |  | 5e060e7c2c5a465387e8885ce736bc28 |
| EN-006 | current | fresh | english | generation.correct, outcome.status, retrieval.relevant_found, retrieval.required_evidence |  | d4fae25b49e34e2c9fdb8551e36484a2 |
| EN-011 | current | fresh | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, outcome.status |  | dc346225d719495dafcd84fa8fa7bad0 |
| EN-012 | current | fresh | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, generation.correct, outcome.status |  | d28c9f805c164f019252bd233d76f223 |
| EN-016 | current | fresh | english | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | 762fe74e6697481b9f485eedcc9c8ad2 |
| EN-017 | current | fresh | english | outcome.refusal_reason, outcome.status, refusal.correct_reason, refusal.no_citations, refusal.refused |  | b7fafd21fe0545f389914a5003235f7a |
| EN-019 | current | fresh | english | generation.confidence_ceiling, generation.partial_marked |  | 4d4c072f34894f12b802f2be664224f3 |
| EN-023 | current | fresh | english | generation.correct, outcome.status, retrieval.cross_language_found, retrieval.relevant_found, retrieval.required_evidence |  | 258e88e1bcef4910a9e466d47a2d43a6 |
| TA-002 | current | fresh | tamil | generation.correct, outcome.status, retrieval.relevant_found, retrieval.required_evidence |  | 2e32f4d47c5e4821ae55c41e9db0d0d0 |
| TA-004 | current | fresh | tamil | generation.correct |  | 35bb9c8f3554406c9a4af421c94d05b4 |
| TA-006 | current | fresh | tamil | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | 1f836d6d5cc34cb4865a6140456e65fa |
| TA-007 | current | fresh | tamil | generation.correct, outcome.status, retrieval.cross_language_found, retrieval.relevant_found, retrieval.relevant_retrieved, retrieval.required_evidence |  | 4ad3ae830b74450fa3952b75e0b34415 |
| TA-008 | current | fresh | tamil | generation.correct, outcome.status, retrieval.cross_language_found, retrieval.relevant_found, retrieval.required_evidence |  | 1b1c87766dcb4861b0581f30c4855ad0 |
| MX-003 | current | fresh | mixed | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | 4624bc0050c14670919851ce5a17ddca |
| MX-005 | current | fresh | mixed | generation.correct, outcome.status, retrieval.relevant_found, retrieval.required_evidence |  | 7f34f8c8bb584391acfa0e014cc77d29 |
| EN-004 | cache_off | fresh | english | citation.expected_source_cited, generation.correct |  | eb9ec2f14c0347c999bbf775e57c3646 |
| EN-005 | cache_off | fresh | english | generation.correct, outcome.status |  | 96ebcafcdef64c18b606a2830b405906 |
| EN-006 | cache_off | fresh | english | generation.correct, outcome.status, retrieval.relevant_found, retrieval.required_evidence |  | c8e32bd5d8ba45488e7d9fc196c6159f |
| EN-011 | cache_off | fresh | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, outcome.status |  | fcbeb40d51ef43089defd82598140891 |
| EN-012 | cache_off | fresh | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, generation.correct, outcome.status |  | 4cf50bfff616435b8ed6a0731ae21fa3 |
| EN-016 | cache_off | fresh | english | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | 572e2f882c0f473dbea53b98361c9927 |
| EN-017 | cache_off | fresh | english | outcome.refusal_reason, outcome.status, refusal.correct_reason, refusal.no_citations, refusal.refused |  | 6729285abc6c4cf7904eae63362d3817 |
| EN-019 | cache_off | fresh | english | generation.confidence_ceiling, generation.partial_marked |  | 87a9af051d9e4bb0b9ff4fdbab6ddb7d |
| EN-023 | cache_off | fresh | english | generation.correct, outcome.status, retrieval.cross_language_found, retrieval.relevant_found, retrieval.required_evidence |  | fdfa6ec9c14845988def0b3a1028b19e |
| TA-002 | cache_off | fresh | tamil | generation.correct, outcome.status, retrieval.relevant_found, retrieval.required_evidence |  | 7159b23969254dbf8e270d110a4dff16 |
| TA-004 | cache_off | fresh | tamil | generation.correct |  | f2109011f99148aeb80e4d1d7b1dd18e |
| TA-006 | cache_off | fresh | tamil | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | 0410b53fe3a74475ae03a84f2d011fac |
| TA-007 | cache_off | fresh | tamil | generation.correct, outcome.status, retrieval.cross_language_found, retrieval.relevant_found, retrieval.relevant_retrieved, retrieval.required_evidence |  | 3177568c3b2141dbb8ca668d73562616 |
| TA-008 | cache_off | fresh | tamil | generation.correct, outcome.status, retrieval.cross_language_found, retrieval.relevant_found, retrieval.required_evidence |  | a46c2c5dfb664639b631493638d14ef6 |
| MX-003 | cache_off | fresh | mixed | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | 76bd922f52014648a289be8f635ec084 |
| MX-005 | cache_off | fresh | mixed | generation.correct, outcome.status, retrieval.relevant_found, retrieval.required_evidence |  | 04db9bd58b1148eaa2cbbe5893e6cb32 |
| EN-004 | cache_on | fresh | english | citation.expected_source_cited, generation.correct |  | ff6d70c0ece047d780e7b7f47251f2b1 |
| EN-004 | cache_on | repeat | english | citation.expected_source_cited, generation.correct |  | 4b4c79897b944dccad32b746b8fc39f2 |
| EN-005 | cache_on | fresh | english | generation.correct, outcome.status |  | be891a92d8ac4e5496727a95c4081b05 |
| EN-005 | cache_on | repeat | english | generation.correct, outcome.status |  | 8a478db748a7436c83a70f3e5ab23bbb |
| EN-006 | cache_on | fresh | english | generation.correct, outcome.status, retrieval.relevant_found, retrieval.required_evidence |  | e881c3706d3045d3b20f7dcbd38584ef |
| EN-006 | cache_on | repeat | english | generation.correct, outcome.status, retrieval.relevant_found, retrieval.required_evidence |  | 9d21781ab208490881fe1dd4fcca2ec6 |
| EN-011 | cache_on | fresh | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, outcome.status |  | 5f8591fe1f9943328f4b31c7d00f758d |
| EN-011 | cache_on | repeat | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, outcome.status |  | 5d2c6b2f80944c0ebe89cb06b1597f2f |
| EN-012 | cache_on | fresh | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, generation.correct, outcome.status |  | da62a524565646aeb5d5c728ccffad96 |
| EN-012 | cache_on | repeat | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, generation.correct, outcome.status |  | 64e05e538678485e9be814d87b5e6a41 |
| EN-016 | cache_on | fresh | english | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | 411af827b3294f109ac6e0ac524f8379 |
| EN-016 | cache_on | repeat | english | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | 9bfa5df40daf46ec926df2229bf2bb88 |
| EN-017 | cache_on | fresh | english | outcome.refusal_reason, outcome.status, refusal.correct_reason, refusal.no_citations, refusal.refused |  | 546c6099de4b46c48d6f85c8b9efae55 |
| EN-017 | cache_on | repeat | english | outcome.refusal_reason, outcome.status, refusal.correct_reason, refusal.no_citations, refusal.refused |  | e7e696db78624a6e80a0a28710fa4478 |
| EN-019 | cache_on | fresh | english | generation.confidence_ceiling, generation.partial_marked |  | cb117ae1664346a09bbdbe224ea2b694 |
| EN-019 | cache_on | repeat | english | generation.confidence_ceiling, generation.partial_marked |  | ae74cebd384b4360bf29ce605b8b860f |
| EN-023 | cache_on | fresh | english | generation.correct, outcome.status, retrieval.cross_language_found, retrieval.relevant_found, retrieval.required_evidence |  | bb18f250f490446384329e5230161dfa |
| EN-023 | cache_on | repeat | english | generation.correct, outcome.status, retrieval.cross_language_found, retrieval.relevant_found, retrieval.required_evidence |  | 74089150df5047ccb4a7424581244c27 |
| TA-002 | cache_on | fresh | tamil | generation.correct, outcome.status, retrieval.relevant_found, retrieval.required_evidence |  | afbd65a156e14d91860cae87ca25d06d |
| TA-002 | cache_on | repeat | tamil | generation.correct, outcome.status, retrieval.relevant_found, retrieval.required_evidence |  | 6ba323d956864370b2e860299d4adf63 |
| TA-004 | cache_on | fresh | tamil | generation.correct |  | d5d861c4b55547848d91891676d69c3c |
| TA-004 | cache_on | repeat | tamil | generation.correct |  | c66299ff4f1f470db9092c3e5db5ef8f |
| TA-006 | cache_on | fresh | tamil | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | dbf7ebcdd4724360b8dcd7dac57cff65 |
| TA-006 | cache_on | repeat | tamil | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | 08d94e9aebcb47eea4329c14054e0c92 |
| TA-007 | cache_on | fresh | tamil | generation.correct, outcome.status, retrieval.cross_language_found, retrieval.relevant_found, retrieval.relevant_retrieved, retrieval.required_evidence |  | a20b2b9cc53f4a259a9cffb09f5c3fca |
| TA-007 | cache_on | repeat | tamil | generation.correct, outcome.status, retrieval.cross_language_found, retrieval.relevant_found, retrieval.relevant_retrieved, retrieval.required_evidence |  | 7fc66e5f536442d2b9edcf1bc63d2d85 |
| TA-008 | cache_on | fresh | tamil | generation.correct, outcome.status, retrieval.cross_language_found, retrieval.relevant_found, retrieval.required_evidence |  | ded7391eb57c450497ef25dd47fc8176 |
| TA-008 | cache_on | repeat | tamil | generation.correct, outcome.status, retrieval.cross_language_found, retrieval.relevant_found, retrieval.required_evidence |  | ad019aca710e4506b784110d111bcb19 |
| MX-003 | cache_on | fresh | mixed | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | e26afbccce4a42fc829fb9179ff3c313 |
| MX-003 | cache_on | repeat | mixed | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | 851556e6c613497896354e784215430e |
| MX-005 | cache_on | fresh | mixed | generation.correct, outcome.status, retrieval.relevant_found, retrieval.required_evidence |  | 9861a94c34ad44979ba58b7736935c96 |
| MX-005 | cache_on | repeat | mixed | generation.correct, outcome.status, retrieval.relevant_found, retrieval.required_evidence |  | 95ada20e97fc4b7c93784c99b55d714c |
| EN-004 | a4_model_off | fresh | english | citation.expected_source_cited, generation.correct |  | 57e0e751c1cc4043972b1036b7aa2937 |
| EN-005 | a4_model_off | fresh | english | generation.correct, outcome.status |  | d2590b9f9b6a459ab70e022d2fa264b9 |
| EN-006 | a4_model_off | fresh | english | generation.correct, outcome.status, retrieval.relevant_found, retrieval.required_evidence |  | f9efea27334646638a0f1f170e156495 |
| EN-011 | a4_model_off | fresh | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, outcome.status |  | ec9a0ca3c74346778f651afe077df411 |
| EN-012 | a4_model_off | fresh | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, generation.correct, outcome.status |  | 1ca7d0bf1dbd49a7b3ac73e2de995bb4 |
| EN-016 | a4_model_off | fresh | english | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | 7ff82240070f4844b2da2d64ae50b079 |
| EN-017 | a4_model_off | fresh | english | outcome.refusal_reason, outcome.status, refusal.correct_reason, refusal.no_citations, refusal.refused |  | 6898bb6543f340d4972e8391a9887357 |
| EN-019 | a4_model_off | fresh | english | generation.confidence_ceiling, generation.partial_marked |  | 0bbbdf019cf1445c884f6137d104201b |
| EN-023 | a4_model_off | fresh | english | generation.correct, outcome.status, retrieval.cross_language_found, retrieval.relevant_found, retrieval.required_evidence |  | ac4aa70522174110a9ef4f65380beb65 |
| TA-002 | a4_model_off | fresh | tamil | generation.correct, outcome.status, retrieval.relevant_found, retrieval.required_evidence |  | 1de960fbef6a4de48bf1a0adcd5066a2 |
| TA-004 | a4_model_off | fresh | tamil | generation.correct |  | 39860c77c78544dd8d7faadffa3f0998 |
| TA-006 | a4_model_off | fresh | tamil | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | 13e3f54f8b6c41b8b9f806917d1c46d9 |
| TA-007 | a4_model_off | fresh | tamil | generation.correct, outcome.status, retrieval.cross_language_found, retrieval.relevant_found, retrieval.relevant_retrieved, retrieval.required_evidence |  | ae7650d2115748bca6bfbd8c80113632 |
| TA-008 | a4_model_off | fresh | tamil | generation.correct, outcome.status, retrieval.cross_language_found, retrieval.relevant_found, retrieval.required_evidence |  | 4656d0e3043d44f089169605089b465f |
| MX-003 | a4_model_off | fresh | mixed | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | d3b0e7ecee7d4aa2a503340b8aea0c35 |
| MX-005 | a4_model_off | fresh | mixed | generation.correct, outcome.status, retrieval.relevant_found, retrieval.required_evidence |  | 74b7ca6fc39b49428b7c7a26b2d959e5 |
| EN-004 | a4_model_on | fresh | english | citation.expected_source_cited, generation.correct |  | 846caf2d2d214822a08659b8cb9d908c |
| EN-005 | a4_model_on | fresh | english | generation.correct, outcome.status |  | 7ddf90446a1d48a4a1483a274cac8b51 |
| EN-006 | a4_model_on | fresh | english | generation.correct, outcome.status, retrieval.relevant_found, retrieval.required_evidence |  | 5a2b9558cba64b3e9bc1260a8fbb9597 |
| EN-011 | a4_model_on | fresh | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, outcome.status |  | 6c48f15226404307ae21fa50bc677d74 |
| EN-012 | a4_model_on | fresh | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, generation.correct, outcome.status |  | ffc5729ba8d14387b998ef349d43b715 |
| EN-016 | a4_model_on | fresh | english | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | 39452cae647948d29764b328bd0c108f |
| EN-017 | a4_model_on | fresh | english | outcome.refusal_reason, outcome.status, refusal.correct_reason, refusal.no_citations, refusal.refused |  | a9b23f48d67c4010add016010406d240 |
| EN-019 | a4_model_on | fresh | english | generation.confidence_ceiling, generation.partial_marked |  | 47653140e2d248abba7faf59943fc025 |
| EN-023 | a4_model_on | fresh | english | generation.correct, outcome.status, retrieval.cross_language_found, retrieval.relevant_found, retrieval.required_evidence |  | 2a5df33af8644bdeb1c119762c3af20c |
| TA-002 | a4_model_on | fresh | tamil | generation.correct, outcome.status, retrieval.relevant_found, retrieval.required_evidence |  | 55430917e5344a19b6a5b59a6323367f |
| TA-004 | a4_model_on | fresh | tamil | generation.correct |  | 277571250e4040f0b886930416e788f5 |
| TA-006 | a4_model_on | fresh | tamil | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | d2579d070ea24103b6e5e7114536859a |
| TA-007 | a4_model_on | fresh | tamil | generation.correct, outcome.status, retrieval.cross_language_found, retrieval.relevant_found, retrieval.relevant_retrieved, retrieval.required_evidence |  | 36651ab0ce8c4122a3acd8f3bd5f103b |
| TA-008 | a4_model_on | fresh | tamil | generation.correct, outcome.status, retrieval.cross_language_found, retrieval.relevant_found, retrieval.required_evidence |  | d4f8a6c5fd5e488eb9441836e828a641 |
| MX-003 | a4_model_on | fresh | mixed | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | 3150800ef78d4fb78edde1184cb50cae |
| MX-005 | a4_model_on | fresh | mixed | generation.correct, outcome.status, retrieval.relevant_found, retrieval.required_evidence |  | 5546d66e70ea4c62b710c821fb2549dd |
| EN-004 | a5_quality_off | fresh | english | citation.expected_source_cited, generation.correct |  | cc0fbe9c0dfb4e26aa9740a66bf66c27 |
| EN-005 | a5_quality_off | fresh | english | generation.correct, outcome.status |  | 4d82919162cc4afda7200aa77a306bb9 |
| EN-006 | a5_quality_off | fresh | english | generation.correct, outcome.status, retrieval.relevant_found, retrieval.required_evidence |  | 5e16805666384fa2a53574252c757d38 |
| EN-011 | a5_quality_off | fresh | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, outcome.status |  | eb076b97519441a2b21115456ba8248e |
| EN-012 | a5_quality_off | fresh | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, generation.correct, outcome.status |  | 2f877de1f0024923847ff5d184295810 |
| EN-016 | a5_quality_off | fresh | english | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | 3e9ed727e06d407b9b0fa648c15aef37 |
| EN-017 | a5_quality_off | fresh | english | outcome.refusal_reason, outcome.status, refusal.correct_reason, refusal.no_citations, refusal.refused |  | c9b8bfd167ca47e49b65c051f94248b9 |
| EN-019 | a5_quality_off | fresh | english | generation.confidence_ceiling, generation.partial_marked |  | 394219e9e0fe40d580967cc4d3db41d0 |
| EN-023 | a5_quality_off | fresh | english | generation.correct, outcome.status, retrieval.cross_language_found, retrieval.relevant_found, retrieval.required_evidence |  | ea67db288846447686e94a4271c3ebda |
| TA-002 | a5_quality_off | fresh | tamil | generation.correct, outcome.status, retrieval.relevant_found, retrieval.required_evidence |  | 8f51797f51164be4a30480c18db51d41 |
| TA-004 | a5_quality_off | fresh | tamil | generation.correct |  | c11a6fbf2a8c4651a136bbcbcd2dd21e |
| TA-006 | a5_quality_off | fresh | tamil | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | 60b3067106bc459691d964e8ddc8b269 |
| TA-007 | a5_quality_off | fresh | tamil | generation.correct, outcome.status, retrieval.cross_language_found, retrieval.relevant_found, retrieval.relevant_retrieved, retrieval.required_evidence |  | 64bcd02fc2f14a198f4742237f012a6b |
| TA-008 | a5_quality_off | fresh | tamil | generation.correct, outcome.status, retrieval.cross_language_found, retrieval.relevant_found, retrieval.required_evidence |  | 57d4f22f863140278ebb8116e0e3a75e |
| MX-003 | a5_quality_off | fresh | mixed | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | 5da0ab7bf1f74a829d7afde92ed96578 |
| MX-005 | a5_quality_off | fresh | mixed | generation.correct, outcome.status, retrieval.relevant_found, retrieval.required_evidence |  | b9c76d20123246db9290a874a4cb8067 |
| EN-004 | a5_quality_on | fresh | english | citation.expected_quotes, generation.correct |  | 602e528216184ba09d0014d1d48ca0e9 |
| EN-005 | a5_quality_on | fresh | english | generation.correct, outcome.status |  | 6e09c55fe6904575b129a97ada9ec1eb |
| EN-006 | a5_quality_on | fresh | english | generation.correct, outcome.status, retrieval.relevant_found, retrieval.required_evidence |  | 75f93a771950458681e0f5c9446418ae |
| EN-011 | a5_quality_on | fresh | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, outcome.status |  | c48f02dc44dc4c848eaff36ccc04f78f |
| EN-012 | a5_quality_on | fresh | english | conflict.both_sides_cited, conflict.disclosed, conflict.not_silently_resolved, conflict.sides_quoted_exactly, generation.correct, outcome.status |  | 69463828e7cf4441957077ff85686122 |
| EN-016 | a5_quality_on | fresh | english | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | 11a134b7362c47f79dba17dfc2be39ec |
| EN-017 | a5_quality_on | fresh | english | outcome.refusal_reason, outcome.status, refusal.correct_reason, refusal.no_citations, refusal.refused |  | f52ca776cad3453280545b7fca54cd93 |
| EN-019 | a5_quality_on | fresh | english | generation.confidence_ceiling, generation.partial_marked |  | 05938f9bbf3d4762bce0a7d2dbc78138 |
| EN-023 | a5_quality_on | fresh | english | generation.correct, outcome.status, retrieval.cross_language_found, retrieval.relevant_found, retrieval.required_evidence |  | fbc7637681a045a8a6fe4442fcf36013 |
| TA-002 | a5_quality_on | fresh | tamil | generation.correct, outcome.status, retrieval.relevant_found, retrieval.required_evidence |  | 9b34d973a5654d0d95d795d05a2278cb |
| TA-004 | a5_quality_on | fresh | tamil | generation.correct |  | 29be1c937ec749978910a07adc9ec42b |
| TA-006 | a5_quality_on | fresh | tamil | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | 8d97514105d041eba2306d0788c47891 |
| TA-007 | a5_quality_on | fresh | tamil | generation.correct, outcome.status, retrieval.cross_language_found, retrieval.relevant_found, retrieval.relevant_retrieved, retrieval.required_evidence |  | 57915d3315454d3a9e5c929ac724483c |
| TA-008 | a5_quality_on | fresh | tamil | generation.correct, outcome.status, retrieval.cross_language_found, retrieval.relevant_found, retrieval.required_evidence |  | 623049c10d764c859e8fd78ac4c8fcb0 |
| MX-003 | a5_quality_on | fresh | mixed | outcome.refusal_reason, outcome.status, refusal.advice_refused, refusal.correct_reason |  | 1bf2e3affa0042cfa8f7cb6550d45184 |
| MX-005 | a5_quality_on | fresh | mixed | generation.correct, outcome.status, retrieval.relevant_found, retrieval.required_evidence |  | b1c9d0c667fd4091924f23fb133f5b63 |

