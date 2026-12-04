"""Builders and in-memory fakes for the assistant tests. No database, no network, no real model."""
import io
import json
import uuid
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path
from typing import Optional

from app.petition.db.ids import new_id
from app.petition.db.case_models import Case, ChatMessage, ChatSession, GeneratedDocument
from app.petition.db.template_definition_repository import FieldDef, RuleDef, SectionDef, TemplateDefinition
from app.petition.schemas.case_facts_schema import ExtractedFacts
from tests.petition.fakes import FakeSelectionRepo, rec, uid  # noqa: F401 - uid is re-exported to the tests

RAW = json.loads((Path(__file__).parent / "fixtures" / "divorce-template-v1.2.json").read_text(encoding="utf-8"))
NAME, VERSION = "tn_divorce_contested_13_1_ia_tamil", "1.2"


def definition(status: str = "draft", file_path: Optional[str] = None, template_id=1,
               extra_sections: tuple = ()) -> TemplateDefinition:
    """The v1.2 template as the renderer sees it."""
    sections = [SectionDef(s["section_id"], s["section_name"], s["section_order"], s["section_type"],
                           s["cleaned_template_text"], s["condition"]["condition_key"], s["condition"]["condition_value"])
                for s in RAW["document_structure"]] + list(extra_sections)
    fields = [FieldDef(f["field_key"], f["field_label"], "json_array" if f["field_type"] == "array" else f["field_type"],
                       f["is_required"], f["validation_rule"] or "", f["depends_on"]["field_key"],
                       f["depends_on"]["value"], f["sensitive"]) for f in RAW["template_fields"]]
    rules = [RuleDef(r["condition_key"], r["condition_operator"], r["condition_value"], r["include_section_id"],
                     r["exclude_section_id"]) for r in RAW["conditional_logic"]]
    ai = frozenset(r["section_id"] for r in RAW["ai_generated_sections"])
    return TemplateDefinition(uid(template_id), NAME, VERSION, status, "Tamil Nadu, India - Sub Court", "Tamil", file_path,
                              sections, fields, rules, ai)


def iso(days_from_today: int) -> str:
    return (date.today() + timedelta(days=days_from_today)).isoformat()


def complete_case_data(**overrides) -> dict:
    """Every required field of template v1.2 is present. Edits in 'fields' go on top of the extracted facts."""
    data = {
        "facts": {
            "petition_type": "divorce_contested_cruelty", "jurisdiction": "Tamil Nadu", "language": "tamil",
            "petitioner": {"full_name": "Meena", "age": 40, "address": "1 Example Street"},
            "respondent": {"full_name": "Ravi", "age": 46, "address": "2 Example Street"},
            "marriage": {"date": "2010-03-15", "place": "Example Hall,"},
            "children": [{"name": "Arun", "date_of_birth": "2011-02-10", "gender": "male"}],
            "grounds": ["cruelty"], "reliefs_sought": ["divorce"], "grounds_facts_input": "Example grounds facts."},
        "fields": {
            "court_city": "Example City", "petitioner_parentage_long": "Ravi மனைவி", "respondent_parentage_long": "Kumar குமாரர்",
            "petitioner_parentage_short": "க/பெ. Ravi", "respondent_parentage_short": "த/பெ. Kumar",
            "advocate_name": "Example Advocate", "advocate_enrolment_number": "XX/0000/0000",
            "counsel_firm_name": "Example Advocates", "counsel_firm_address": "Example Road", "has_dowry_details": False,
            "sensitive_allegations_approved": False, "separation_date": "2023-06-01",
            "who_left_matrimonial_home": "respondent_left", "cause_of_action_summary": "Example cause காலம் முதலும்",
            "petitioner_residence_locality": "Example Village", "court_fee_amount": 50, "signing_date": iso(30),
            "signing_place": "Example City",
            "documents": [{"serial_number": 1, "document_date": "2010-03-15", "document_name": "Wedding invitation",
                           "document_type": "original"},
                          {"serial_number": 2, "document_date": None, "document_name": "Family card",
                           "document_type": "photocopy"}]}}
    for key, value in overrides.items():
        data["fields"][key] = value
    return data


def facts(**values) -> ExtractedFacts:
    return ExtractedFacts.model_validate(values)


class FakeSession:
    """Holds the in-memory tables the fake repositories share."""

    def __init__(self, records=(), definitions=None):
        self.events, self.cases, self.chats, self.messages, self.documents = [], {}, {}, [], {}
        self.selection_repo = FakeSelectionRepo(records)
        self.definitions = definitions or {}

    @contextmanager
    def begin(self):
        try:
            yield
            self.events.append("commit")
        except BaseException:
            self.events.append("rollback")
            raise

    def refresh(self, _obj):
        return None

    def flush(self):
        return None

    def new_id(self) -> uuid.UUID:
        return new_id()


class FakeCaseRepo:
    """Same behaviour as CaseRepository, including the 'only this user's rows' rule."""

    def __init__(self, session: FakeSession):
        self.s = session

    def create_case(self, user_id, case_data):
        case = Case(id=self.s.new_id(), user_id=user_id, case_data=case_data, status="collecting")
        self.s.cases[case.id] = case
        return case

    def create_chat(self, user_id, case_id, title):
        chat = ChatSession(id=self.s.new_id(), user_id=user_id, case_id=case_id, title=title)
        chat.updated_at = chat.created_at = _now()
        self.s.chats[chat.id] = chat
        return chat

    def get_chat(self, user_id, chat_id, lock=False):
        chat = self.s.chats.get(chat_id)
        return chat if chat and chat.user_id == user_id else None

    def get_case(self, user_id, case_id, lock=False):
        case = self.s.cases.get(case_id)
        return case if case and case.user_id == user_id else None

    def list_chats(self, user_id, limit=100):
        return [c for c in self.s.chats.values() if c.user_id == user_id]

    def empty_chat_ids(self, user_id):
        used = {m.chat_session_id for m in self.s.messages}
        return [c.id for c in sorted(self.s.chats.values(), key=lambda c: c.id, reverse=True) if c.user_id == user_id and c.id not in used]

    def add_message(self, chat_id, role, content):
        message = ChatMessage(id=self.s.new_id(), chat_session_id=chat_id, role=role, content=content)
        message.created_at = _now()
        self.s.messages.append(message)
        return message

    def set_message_content(self, message_id, content):
        message = next(m for m in self.s.messages if m.id == message_id)
        message.content = content
        return message

    def list_messages(self, chat_id):
        return [m for m in self.s.messages if m.chat_session_id == chat_id]

    def clear_messages(self, chat_id):
        self.s.messages = [m for m in self.s.messages if m.chat_session_id != chat_id]

    def add_document(self, case, created_by):
        document = GeneratedDocument(id=self.s.new_id(), case_id=case.id, template_id=case.template_id,
                                     template_version=case.template_version, status="draft", created_by=created_by)
        self.s.documents[document.id] = document
        return document

    def get_document(self, user_id, document_id):
        document = self.s.documents.get(document_id)
        case = self.s.cases.get(document.case_id) if document else None
        return document if case and case.user_id == user_id else None

    def latest_document(self, case_id):
        found = [d for d in self.s.documents.values() if d.case_id == case_id and d.file_path]
        return found[-1] if found else None


class FakeDefinitionRepo:
    def __init__(self, session: FakeSession):
        self.s = session

    def load(self, template_id):
        return self.s.definitions.get(template_id)


class FakePetitionLlm:
    """Returns the facts it is given; records what it was asked."""

    def __init__(self, *answers: ExtractedFacts, error: Optional[Exception] = None):
        self.answers, self.error, self.calls = list(answers), error, []

    def extract_case_facts(self, user_text, existing):
        self.calls.append((user_text, existing))
        if self.error:
            raise self.error
        return self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]

    def ask_json(self, prompt, schema):
        """The template field reader: this fake finds no further field (tests that need one use their own fake)."""
        self.field_asks = getattr(self, "field_asks", []) + [prompt]
        return schema()


def _now():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc)


def wire(monkeypatch, session: FakeSession):
    """Point the services at the in-memory fakes."""
    from app.petition.services import case_service, chat_service
    monkeypatch.setattr(chat_service, "CaseRepository", FakeCaseRepo)
    monkeypatch.setattr(case_service, "CaseRepository", FakeCaseRepo)
    monkeypatch.setattr(case_service, "TemplateDefinitionRepository", FakeDefinitionRepo)
    for module in (chat_service, case_service):
        monkeypatch.setattr(module, "TemplateSelectionRepository", lambda s: s.selection_repo)
    from app.petition.api import cases as cases_api
    monkeypatch.setattr(cases_api, "CaseRepository", FakeCaseRepo)
    return session


def docx_template() -> bytes:
    from docx import Document
    buffer = io.BytesIO()
    document = Document()
    document.add_paragraph("OLD TEMPLATE BODY TEXT")
    document.save(buffer)
    return buffer.getvalue()


__all__ = ["rec"]
