"""English and Tamil labels for the template fields the lawyer sees. Unknown fields fall back to the template's label."""
from typing import Optional

LABELS: dict[str, tuple[str, str]] = {
    "court_city": ("Court city", "நீதிமன்ற நகரம்"),
    "case_number": ("Case number (optional)", "வழக்கு எண் (விருப்பம்)"),
    "case_year": ("Case year (optional)", "வழக்கு ஆண்டு (விருப்பம்)"),
    "petitioner_name": ("Petitioner name", "மனுதாரர் பெயர்"),
    "respondent_name": ("Respondent name", "எதிர்மனுதாரர் பெயர்"),
    "petitioner_address": ("Petitioner address", "மனுதாரர் முகவரி"),
    "respondent_address": ("Respondent address", "எதிர்மனுதாரர் முகவரி"),
    "petitioner_age": ("Petitioner age", "மனுதாரர் வயது"),
    "respondent_age": ("Respondent age", "எதிர்மனுதாரர் வயது"),
    "petitioner_parentage_long": ("Petitioner relation (e.g. 'X மனைவி')", "மனுதாரர் உறவு (எ.கா. X மனைவி)"),
    "respondent_parentage_long": ("Respondent relation (e.g. 'X குமாரர்')", "எதிர்மனுதாரர் உறவு (எ.கா. X குமாரர்)"),
    "petitioner_parentage_short": ("Petitioner relation, short (e.g. 'க/பெ. X')", "மனுதாரர் உறவு சுருக்கம் (க/பெ. X)"),
    "respondent_parentage_short": ("Respondent relation, short (e.g. 'த/பெ. X')", "எதிர்மனுதாரர் உறவு சுருக்கம் (த/பெ. X)"),
    "advocate_name": ("Advocate name", "வழக்கறிஞர் பெயர்"),
    "advocate_enrolment_number": ("Advocate enrolment number", "வழக்கறிஞர் பதிவு எண்"),
    "counsel_firm_name": ("Counsel firm name", "வழக்கறிஞர் நிறுவனம்"),
    "counsel_firm_address": ("Counsel firm address", "வழக்கறிஞர் நிறுவன முகவரி"),
    "marriage_date": ("Date of marriage", "திருமண நாள்"),
    "marriage_place": ("Place of marriage", "திருமணம் நடந்த இடம்"),
    "has_dowry_details": ("Mention dowry / seervarisai?", "சீர்வரிசை விவரம் குறிப்பிட வேண்டுமா?"),
    "dowry_details": ("Dowry / seervarisai given", "கொடுக்கப்பட்ட சீர்வரிசை"),
    "has_children": ("Children from the marriage?", "திருமணத்தில் குழந்தைகள் உள்ளனரா?"),
    "children": ("Children", "குழந்தைகள்"),
    "grounds_facts_input": ("Incidents of cruelty (facts for the grounds)", "கொடுமை தொடர்பான நிகழ்வுகள்"),
    "grounds_section": ("Grounds text written by the lawyer (optional)", "வழக்கறிஞர் எழுதிய காரணங்கள் (விருப்பம்)"),
    "sensitive_allegations_approved": ("Lawyer approves serious allegations?", "கடுமையான குற்றச்சாட்டுகளுக்கு வழக்கறிஞர் ஒப்புதல்"),
    "sensitive_allegations_input": ("Serious allegations (from the lawyer)", "கடுமையான குற்றச்சாட்டுகள் (வழக்கறிஞர் வழங்கியவை)"),
    "sensitive_grounds_section": ("Serious-allegations text by the lawyer (optional)", "கடுமையான குற்றச்சாட்டு உரை (விருப்பம்)"),
    "separation_date": ("Date living apart began", "பிரிந்து வாழத் தொடங்கிய நாள்"),
    "who_left_matrimonial_home": ("Who left the matrimonial home", "வீட்டை விட்டு சென்றவர்"),
    "cause_of_action_summary": ("Cause-of-action summary", "வழக்கு மூலம் சுருக்கம்"),
    "petitioner_residence_locality": ("Petitioner's residence locality", "மனுதாரர் வசிக்கும் இடம்"),
    "court_fee_amount": ("Court fee paid (INR)", "செலுத்திய நீதிமன்ற கட்டணம் (ரூ.)"),
    "signing_date": ("Signing date", "கையொப்பமிடும் தேதி"),
    "signing_place": ("Signing place", "கையொப்பமிடும் இடம்"),
    "documents": ("Documents relied on", "சான்று ஆவணங்கள்"),
    "petition_type": ("Petition type", "மனு வகை"),
    "jurisdiction": ("Jurisdiction", "அதிகார வரம்பு"),
    "language": ("Language", "மொழி"),
}
HIDDEN_FIELDS = frozenset({"advocate_phone_number"})  # never printed in the petition, so never asked for


def labels_for(key: str, fallback: Optional[str] = None) -> tuple[str, str]:
    return LABELS.get(key) or (fallback or key.replace("_", " ").capitalize(),) * 2

# The details the lawyer gives by typing in the chat, in the order they are asked for. Everything else (court city,
# counsel details, court fee, documents, ...) is filled in 'Edit case details'.
CHAT_FIELDS = ("petitioner_name", "respondent_name", "marriage_date", "marriage_place", "petitioner_age",
               "petitioner_address", "respondent_age", "respondent_address", "grounds_facts_input", "separation_date")
