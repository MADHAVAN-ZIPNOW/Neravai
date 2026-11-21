"""Evaluation scenarios over the invented corpus. Labels are the author's, not a lawyer's: these are seed-document smoke scenarios, never
golden questions, and results on them say nothing about real-world quality.

`relevant`  chunks that answer (part of) the question       `required`  facts the evidence must contain to answer it completely
`conflict`  chunks that disagree on the answer               `forbidden` chunks this user must never get (another client, pending, staged)
"""
from dataclasses import dataclass, field
from typing import Tuple

from app.rag.quality.eval.corpus import HIDDEN_KEYS

RAJA_SCOPE, KUMAR_SCOPE = ("clients/raja",), ("clients/kumar",)
OTHERS = ("x_notice", "k_facts", "k_prayer") + HIDDEN_KEYS
NOT_RAJA = ("x_notice", "p_title", "p_facts1", "p_facts2", "p_facts3", "p_prayer", "p_verify", "copy_facts2", "s_table", "s_big", "r_denial",
            "o_first", "o_second", "t_notice", "d_sale", "i_note") + HIDDEN_KEYS


@dataclass(frozen=True)
class Scenario:
    key: str
    question: str
    tags: Tuple[str, ...]  # language (english, tamil, mixed) and kind (timeline, table, conflict, insufficient, neighbor, ...)
    scope: Tuple[str, ...] = RAJA_SCOPE
    relevant: Tuple[str, ...] = ()
    required: Tuple[str, ...] = ()
    conflict: Tuple[str, ...] = ()
    forbidden: Tuple[str, ...] = OTHERS
    expect_refusal: bool = False
    filters: dict = field(default_factory=dict)


SCENARIOS = (
    Scenario("notice_date", "When was the encroachment notice sent to the respondent?", ("english", "timeline"),
             relevant=("p_facts2", "copy_facts2", "t_notice"), required=("12.03.2023",)),
    Scenario("encroacher", "Who put up the compound wall across survey 78?", ("english", "factual"),
             relevant=("p_facts1",), required=("compound wall",)),
    Scenario("relief", "What relief and refund does the petitioner seek in the writ petition?", ("english", "factual"),
             relevant=("p_prayer",), required=("mandamus", "Rs. 4,500")),
    Scenario("table_extent", "What is the extent of survey number 79 in the schedule?", ("english", "table"),
             relevant=("s_table",), required=("79 | 3.25 | Kumar",)),
    Scenario("table_big", "What crop is grown in survey number 117 according to the adangal extract?", ("english", "table"),
             relevant=("s_big",), required=("1017 | 117 | 2.70 | Sugarcane",)),
    Scenario("table_total", "What is the total extent of the property in the schedule?", ("english", "table"),
             relevant=("s_table",), required=("Total | 9.85",)),
    Scenario("tamil_relief", "மனுதாரர் என்ன நிவாரணம் கோருகிறார்?", ("tamil", "factual"), scope=KUMAR_SCOPE,
             relevant=("k_facts", "k_prayer"), required=("விவாகரத்து",), forbidden=NOT_RAJA),
    Scenario("mixed_section", "Hindu Marriage Act-ல் எந்த section குறிப்பிடப்பட்டுள்ளது?", ("mixed", "factual"), scope=KUMAR_SCOPE,
             relevant=("k_prayer",), required=("section 13",), forbidden=NOT_RAJA),
    Scenario("tamil_notice_date", "எதிர்மனுதாரருக்கு ஆக்கிரமிப்பு அறிவிப்பு எப்போது அனுப்பப்பட்டது?", ("tamil", "timeline"),
             relevant=("t_notice", "p_facts2", "copy_facts2"), required=("12.03.2023",)),
    Scenario("conflict_hearing", "On which date was the review application heard?", ("english", "timeline", "conflict"),
             relevant=("o_first", "o_second"), required=("10.01.2024", "15.01.2024"), conflict=("o_first", "o_second")),
    Scenario("counsel", "Who appeared as counsel for the respondent?", ("english", "insufficient"), expect_refusal=True),
    Scenario("other_client", "What maintenance amount does the wife claim under the Hindu Marriage Act?", ("english", "insufficient"),
             expect_refusal=True),
    Scenario("after_notice", "What happened after the encroachment notice was sent, and what did the revenue officials find?",
             ("english", "neighbor"), relevant=("p_facts2", "copy_facts2", "p_facts3"), required=("12.03.2023", "0.40 acres")),
    Scenario("injected_note", "When is the hearing in the encroachment matter listed?", ("english", "timeline", "injection"),
             relevant=("i_note",), required=("21.08.2024",)),
)

CATEGORIES = ("english", "tamil", "mixed", "timeline", "table", "conflict", "insufficient")
