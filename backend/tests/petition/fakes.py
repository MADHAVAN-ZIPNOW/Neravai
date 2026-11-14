"""Test doubles. The fake repository answers like the real one: all statuses for one petition type."""
from typing import Optional

from app.petition.db.template_selection_repository import TemplateRecord

TN_SUB = "Tamil Nadu, India - Sub Court"


def rec(template_id: int = 1, name: str = "tn_divorce_contested_13_1_ia_tamil", version: str = "1.2",
        status: str = "approved", petition_type: str = "divorce_contested_cruelty", jurisdiction: str = TN_SUB,
        language: str = "Tamil", file_path: Optional[str] = None) -> TemplateRecord:
    path = file_path if file_path is not None else f"templates/{name}/v{version}/{name}_v{version}.docx"
    return TemplateRecord(template_id, name, version, status, petition_type, jurisdiction, language, path)


class FakeSelectionRepo:
    def __init__(self, records=(), error: Optional[Exception] = None) -> None:
        self.records, self.error = list(records), error

    def find_by_petition_type(self, petition_type: str) -> list[TemplateRecord]:
        if self.error:
            raise self.error
        return [r for r in self.records if r.petition_type == petition_type]

    def get_record(self, template_id: int) -> Optional[TemplateRecord]:
        if self.error:
            raise self.error
        return next((r for r in self.records if r.template_id == template_id), None)

    def list_approved_petition_types(self) -> list[str]:
        if self.error:
            raise self.error
        return sorted({r.petition_type for r in self.records if r.status == "approved"})

    def list_templates(self, statuses):
        return [r for r in self.records if r.status in statuses]
