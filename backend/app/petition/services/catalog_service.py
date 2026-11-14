"""The template catalog: every variant (one template_name) of a petition type, with all its versions, so a lawyer can
choose a variant and, if needed, an older version. Only usable templates are listed (approved; drafts too in development)."""
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.petition.core.ai_settings import usable_template_statuses
from app.petition.db.template_models import Template
from app.petition.schemas.builder_schema import CatalogResponse, VariantItem, VersionRef
from app.petition.services.template_selection_service import version_key


def label_for(row: Template) -> str:
    """The variant's own label, or a readable one made from its name."""
    return row.variant_label or row.template_name.replace("_", " ").strip().capitalize()


def list_variants(session: Session, petition_type: Optional[str], jurisdiction: Optional[str], language: Optional[str],
                  statuses: Optional[tuple[str, ...]] = None) -> CatalogResponse:
    stmt = select(Template).where(Template.status.in_(statuses or usable_template_statuses()))
    for column, value in ((Template.petition_type, petition_type), (Template.jurisdiction, jurisdiction),
                          (Template.language, language)):
        if value:
            stmt = stmt.where(column == value)
    groups: dict[str, list[Template]] = {}
    for row in session.execute(stmt).scalars().all():
        groups.setdefault(row.template_name, []).append(row)
    items = []
    for name, rows in groups.items():
        rows.sort(key=lambda r: version_key(r.version), reverse=True)
        newest = rows[0]
        label_row = next((r for r in rows if r.variant_label), newest)
        versions = [VersionRef(template_id=r.id, version=r.version, status=r.status, created_at=r.created_at,
                               is_latest=i == 0) for i, r in enumerate(rows)]
        items.append(VariantItem(variant_key=name, label=label_for(label_row), description=label_row.variant_description
                                 or newest.template_summary, petition_type=newest.petition_type,
                                 jurisdiction=newest.jurisdiction, language=newest.language,
                                 latest_template_id=newest.id, versions=versions))
    return CatalogResponse(variants=sorted(items, key=lambda v: (v.petition_type, v.label)))
