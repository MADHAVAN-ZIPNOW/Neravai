"""The assistant's replies. They are built from rules, not written by the model, so nothing is invented and the
lawyer is asked only for what is missing. The reply is in the language the lawyer typed in (Tamil or English)."""
import re
from typing import Optional

from app.petition.schemas.chat_schema import CaseView, FieldView
from app.petition.services.case_facts import is_blank
from app.petition.services.case_template_selector import SelectionOutcome
from app.petition.services.field_labels import CHAT_FIELDS, LABELS as LABELS_KNOWN, labels_for
from app.petition.services.template_renderer import format_date

TAMIL_LETTERS = re.compile(r"[\u0B80-\u0BFF]")
LATIN_LETTERS = re.compile(r"[A-Za-z]")
STATE_TA = {"Tamil Nadu": "தமிழ்நாடு"}
KIND_TEXT = {  # petition type code -> (Tamil phrase with the object ending, English phrase)
    "divorce_contested_cruelty": ("கொடுமை காரணத்திலான தகராறு விவாகரத்து மனுவை",
                                  "contested divorce petition on the ground of cruelty"),
}
TEXT = {
    "intro": ("I can help prepare a {kind} for the {state} lower court.",
              "{state} கீழ் நீதிமன்றத்திற்கான {kind} தயார் செய்ய உதவ முடியும்."),
    "known": ("Details received so far:", "தற்போது கிடைத்த விவரங்கள்:"),
    "please": ("Please provide the following details:", "தயவுசெய்து பின்வரும் விவரங்களை வழங்கவும்:"),
    "form": ("Fill the other details (court city, counsel details and so on) in 'Edit case details' ({n} left).",
             "மற்ற விவரங்களை (நீதிமன்ற நகரம், வழக்கறிஞர் விவரம் போன்றவை) 'வழக்கு விவரங்களைத் திருத்து' மூலம் நிரப்பவும் ({n})."),
    "ready": ("All required details are collected. Generate petition?",
              "தேவையான அனைத்து விவரங்களும் சேகரிக்கப்பட்டன. மனுவை உருவாக்கலாமா?"),
    "unreadable": ("Could not read these lines, please type them again: {items}.",
                   "இந்த வரிகளைப் படிக்க முடியவில்லை, மீண்டும் தட்டச்சு செய்யவும்: {items}."),
    "dates": ("Please check these dates: {items}.", "இந்த தேதிகளைச் சரிபார்க்கவும்: {items}."),
    "language_note": ("Note: the only template available is in {language}.",
                      "குறிப்பு: தற்போது உள்ள ஒரே வார்ப்புரு {language} மொழியில் உள்ளது."),
    "incomplete": ("To choose the right template I still need: {items}.",
                   "சரியான வார்ப்புருவைத் தேர்ந்தெடுக்க இவை தேவை: {items}."),
    "multiple": ("More than one template fits. Please choose one in the case panel.",
                 "ஒன்றுக்கு மேற்பட்ட வார்ப்புருக்கள் பொருந்துகின்றன. பக்கப் பலகத்தில் ஒன்றைத் தேர்ந்தெடுக்கவும்."),
    "not_found": ("No template matches yet. Please choose a template from the list, or upload one.",
                  "பொருந்தும் வார்ப்புரு இல்லை. பட்டியலில் இருந்து ஒன்றைத் தேர்ந்தெடுக்கவும் அல்லது புதிதாகப் பதிவேற்றவும்."),
    "not_approved": ("The matching template is not approved for production use.",
                     "பொருந்தும் வார்ப்புரு உற்பத்தி பயன்பாட்டிற்கு அங்கீகரிக்கப்படவில்லை."),
    "default_used": ("I used the '{label}' template (v{version}). Say \"another version\" to see the other {n} template(s) for this petition.",
                     "'{label}' வார்ப்புருவை (v{version}) பயன்படுத்தினேன். இந்த மனுவிற்கான மற்ற {n} வார்ப்புருக்களைக் காண \"வேறு வடிவம்\" என்று சொல்லுங்கள்."),
    "more": ("...and {n} more after these.", "...இவற்றுக்குப் பிறகு இன்னும் {n}."),
    "fallback": ("Details noted.", "விவரங்கள் பதிவு செய்யப்பட்டன."),
}
MAX_ASKED = 10  # at most this many questions at once; the rest follow
LANGUAGE_NAME = {"tamil": ("Tamil", "தமிழ்"), "english": ("English", "ஆங்கிலம்")}


def reply_language(content: str, case_language: Optional[str]) -> str:
    """'ta' when the message is mostly Tamil letters, 'en' when mostly Latin; otherwise the case language."""
    tamil, latin = len(TAMIL_LETTERS.findall(content)), len(LATIN_LETTERS.findall(content))
    if tamil > latin:
        return "ta"
    if latin > 0:
        return "en"
    return "ta" if case_language == "tamil" else "en"


def _t(key: str, index: int, **values: str) -> str:
    return TEXT[key][index].format(**values)


def _label(field: FieldView, index: int) -> str:
    return field.label_ta if index == 1 else field.label_en


def _value(field: FieldView) -> str:
    return format_date(field.value) if field.type == "date" else str(field.value)


def _intro(view: CaseView, index: int) -> str:
    template = view.template
    state = (template.jurisdiction.split(",")[0].strip() if template else "") or ""
    kind = KIND_TEXT.get(view.petition_type or "")
    if kind is None:
        return ""
    return _t("intro", index, kind=kind[1 - index] if index == 0 else kind[0],
              state=STATE_TA.get(state, state) if index == 1 else state)


def _no_template(view: CaseView, outcome: Optional[SelectionOutcome], index: int) -> str:
    if outcome is None:
        return ""
    if outcome.question is not None:  # a numbered question with the real options beats a plain list of what is missing
        return outcome.question.render(index)
    if outcome.kind == "incomplete":
        items = ", ".join(labels_for(k)[index] for k in outcome.missing)
        return _t("incomplete", index, items=items)
    return _t(outcome.kind, index) if outcome.kind in ("multiple", "not_found", "not_approved") else ""


def build_reply(view: CaseView, outcome: Optional[SelectionOutcome], lang: str, unreadable: Optional[list[str]] = None) -> str:
    """Intro (first time), what is known, what to provide, then what is left in the edit form."""
    index = 1 if lang == "ta" else 0
    if view.template is None:
        return _no_template(view, outcome, index) or _t("fallback", index)
    blocks: list[str] = []
    if outcome is not None and outcome.kind == "selected":
        blocks.append(_intro(view, index))
        if outcome.others > 0:
            used = view.template
            label = (used.variant_label or used.template_name.replace("_", " ")) if used else ""
            blocks.append(_t("default_used", index, label=label, version=used.version if used else "", n=str(outcome.others)))
    chat = [f for f in view.fields if f.group == "chat"]
    chat_keys = {f.key for f in chat}
    known = [f for f in chat if not is_blank(f.value)]
    missing = [f for f in chat if f.missing]
    if known:
        blocks.append(_t("known", index) + "\n" + "\n".join(f"- {_label(f, index)}: {_value(f)}" for f in known))
    if missing:
        lines = [f"{n}. {_label(f, index)}" for n, f in enumerate(missing[:MAX_ASKED], 1)]
        if len(missing) > MAX_ASKED:
            lines.append(_t("more", index, n=str(len(missing) - MAX_ASKED)))
        blocks.append(_t("please", index) + "\n" + "\n".join(lines))
    form_missing = [k for k in view.missing if k not in chat_keys]
    if not missing and form_missing:
        blocks.append(_t("form", index, n=str(len(form_missing))))
    if unreadable:
        names = ", ".join(labels_for(k)[index] if k in LABELS_KNOWN else k for k in unreadable)
        blocks.append(_t("unreadable", index, items=names))
    if view.date_problems:
        blocks.append(_t("dates", index, items="; ".join(view.date_problems)))
    wanted, got = (view.language or "").lower(), view.template.language.lower()
    if wanted in LANGUAGE_NAME and wanted != got:
        blocks.append(_t("language_note", index, language=LANGUAGE_NAME.get(got, (got, got))[index]))
    if view.can_generate:
        blocks.append(_t("ready", index))
    return "\n\n".join(b for b in blocks if b) or _t("fallback", index)
