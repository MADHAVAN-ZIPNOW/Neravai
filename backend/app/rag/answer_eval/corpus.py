"""The INVENTED corpus for the A7 seed evaluation: the A5 corpus plus documents for the cases A7 must measure. Every name, number, date and
amount is made up; nothing comes from a client file.

Added: two documents that disagree on an amount (A4's code-side check finds this), two that take opposite legal positions (it cannot), one
document that contradicts itself on a date (in two chunks; also not detectable by the code), a Tamil table, and a Tamil affidavit holding a
fact that exists nowhere in English (an English question must reach it across languages).
"""
from typing import Dict, List

from app.rag.quality.eval.corpus import CORPUS, RAJA, Chunk, Doc

MEENA = "clients/meena/rc-77"
TAMIL_TABLE = "சர்வே எண் | பரப்பு (ஏக்கர்) | உரிமையாளர்\n201 | 1.75 | மீனாட்சி\n202 | 2.40 | சுந்தரம்\nமொத்தம் | 4.15 | -"

EXTRA: List[Doc] = [
    Doc("rent_agreement", MEENA, "rental_agreement", "english", [
        Chunk("ra_rent", "The tenant Meenakshi agreed to pay a monthly rent of Rs. 8,000 for the shop at Door No. 14, Gandhi Road, Vellore.",
              "TERMS", (1, 1)),
        Chunk("ra_signed", "This rental agreement was signed by the landlord and the tenant on 05.02.2022 at Vellore.", "EXECUTION", (2, 2)),
        Chunk("ra_witness", "The witnesses attest that the rental agreement was signed by both parties on 07.02.2022 in their presence.",
              "ATTESTATION", (3, 3))], case_number="RCOP 77/2023", court="Rent Controller, Vellore", document_date="2022-02-05"),
    Doc("rent_ledger", MEENA, "account_statement", "english", [
        Chunk("le_rent", "The landlord's ledger records the monthly rent of the shop at Door No. 14 as Rs. 9,500 from March 2022.", "LEDGER", (1, 1))],
        case_number="RCOP 77/2023", court="Rent Controller, Vellore", document_date="2023-01-10"),
    Doc("eviction_petition", MEENA, "petition", "english", [
        Chunk("ev_landlord", "The landlord contends that the tenant is a wilful defaulter in paying rent and is liable to be evicted.",
              "GROUNDS", (2, 2))], case_number="RCOP 77/2023", court="Rent Controller, Vellore", document_date="2023-03-01"),
    Doc("tenant_counter", MEENA, "counter_affidavit", "english", [
        Chunk("tc_tenant", "The tenant contends that she is not a wilful defaulter in paying rent because the landlord refused the rent sent "
                           "by money order.", "COUNTER", (1, 1))], case_number="RCOP 77/2023", court="Rent Controller, Vellore",
        document_date="2023-04-12"),
    Doc("tamil_table", MEENA, "land_record", "tamil", [Chunk("tt_table", TAMIL_TABLE, "நில விவரம்", (1, 1))],
        case_number="RCOP 77/2023", court="Rent Controller, Vellore", document_date="2022-01-15"),
    Doc("tamil_affidavit", RAJA, "affidavit", "tamil", [
        Chunk("ta_party", "இந்த பிரமாண வாக்குமூலத்தை மனுதாரர் ராஜன் தாக்கல் செய்கிறார்.", "தொடக்கம்", (1, 1)),
        Chunk("ta_witness", "சாட்சி முருகன் 05.06.2023 அன்று சர்வே எண் 78 நிலத்தை நேரில் பார்வையிட்டார்.",
              "சாட்சியம்", (2, 2))]),
]

CORPUS_A7: List[Doc] = list(CORPUS) + EXTRA
DOCUMENT_KEYS = tuple(doc.key for doc in CORPUS_A7)
CHUNK_DOCUMENT: Dict[str, str] = {chunk.key: doc.key for doc in CORPUS_A7 for chunk in doc.chunks}
LANGUAGE_OF: Dict[str, str] = {doc.key: doc.language for doc in CORPUS_A7}
