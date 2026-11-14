"""Checks and cleans one edited value before it is stored on a case."""
from datetime import date
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from app.petition.db.template_definition_repository import FieldDef
from app.petition.services.case_facts import enum_values, is_blank

TEXT_LIMIT = 5000


class InvalidValue(ValueError):
    pass


class ChildItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=200)
    date_of_birth: str
    gender: str = Field(pattern=r"^(male|female)$")

    @field_validator("date_of_birth")
    @classmethod
    def real_date(cls, value: str) -> str:
        return date.fromisoformat(value).isoformat()


class DocumentItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    serial_number: int = Field(ge=1, le=999)
    document_date: str | None = None
    document_name: str = Field(min_length=1, max_length=300)
    document_type: str = Field(pattern=r"^(original|certified_copy|photocopy)$")

    @field_validator("document_date")
    @classmethod
    def real_date(cls, value: str | None) -> str | None:
        return date.fromisoformat(value).isoformat() if value else None


ARRAY_ITEMS = {"children": ChildItem, "documents": DocumentItem}


def _array(definition: FieldDef, value: Any) -> list[dict]:
    item = ARRAY_ITEMS.get(definition.key)
    if item is None or not isinstance(value, list) or len(value) > 50:
        raise InvalidValue(f"{definition.key} must be a list of valid rows")
    try:
        return [item.model_validate(row).model_dump() for row in value]
    except (ValidationError, ValueError) as exc:
        raise InvalidValue(f"{definition.key}: a row is not valid") from exc


def coerce_value(definition: FieldDef, value: Any) -> Any:
    """Returns the cleaned value, or None to clear it. Raises InvalidValue with a message safe to show."""
    if is_blank(value) and not isinstance(value, bool):
        return None
    kind = definition.type
    if kind == "json_array":
        return _array(definition, value)
    if kind == "boolean":
        if not isinstance(value, bool):
            raise InvalidValue(f"{definition.key} must be true or false")
        return value
    if kind == "number":
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
            raise InvalidValue(f"{definition.key} must be a number")
        return value
    if not isinstance(value, str) or len(value) > TEXT_LIMIT:
        raise InvalidValue(f"{definition.key} must be text of up to {TEXT_LIMIT} characters")
    text = value.strip()
    if kind == "date":
        try:
            return date.fromisoformat(text).isoformat()
        except ValueError as exc:
            raise InvalidValue(f"{definition.key} must be a date as YYYY-MM-DD") from exc
    if kind == "enum" and enum_values(definition) and text not in enum_values(definition):
        raise InvalidValue(f"{definition.key} must be one of: {', '.join(enum_values(definition))}")
    return text
