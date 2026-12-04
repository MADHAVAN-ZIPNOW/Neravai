"""Read-only queries used to choose and download templates. ORM bindings only, no string SQL."""
import uuid
from dataclasses import dataclass
from typing import Optional

from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from app.petition.db.template_models import Template

RECORD_COLUMNS = (Template.id, Template.template_name, Template.version, Template.status, Template.petition_type,
                  Template.jurisdiction, Template.language, Template.file_path, Template.variant_label,
                  Template.variant_description)


@dataclass(frozen=True)
class TemplateRecord:
    template_id: uuid.UUID
    template_name: str
    version: str
    status: str
    petition_type: str
    jurisdiction: str
    language: str
    file_path: Optional[str]
    variant_label: Optional[str] = None
    variant_description: Optional[str] = None


def _record(row) -> TemplateRecord:
    return TemplateRecord(*row)


class TemplateSelectionRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    @staticmethod
    def build_query(petition_type: str) -> Select:
        """The petition type is the only value from the request, and it travels as a bound parameter."""
        return select(*RECORD_COLUMNS).where(Template.petition_type == petition_type)

    def find_by_petition_type(self, petition_type: str) -> list[TemplateRecord]:
        """Every template of this type in any status; the service decides which ones may be used."""
        return [_record(row) for row in self.session.execute(self.build_query(petition_type)).all()]

    def get_record(self, template_id: uuid.UUID) -> Optional[TemplateRecord]:
        stmt = select(*RECORD_COLUMNS).where(Template.id == template_id)
        row = self.session.execute(stmt).one_or_none()
        return _record(row) if row else None

    def list_approved_petition_types(self) -> list[str]:
        stmt = select(Template.petition_type).where(Template.status == "approved").distinct()
        return sorted(self.session.execute(stmt).scalars().all())

    def list_templates(self, statuses: tuple[str, ...]) -> list[TemplateRecord]:
        """Templates a user may pick by hand (for the 'choose a template' list)."""
        stmt = select(*RECORD_COLUMNS).where(Template.status.in_(statuses)).order_by(Template.template_name,
                                                                                    Template.version)
        return [_record(row) for row in self.session.execute(stmt).all()]
