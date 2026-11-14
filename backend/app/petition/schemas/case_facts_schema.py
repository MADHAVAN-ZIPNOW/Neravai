"""Pydantic v2 schema for the facts the model extracts. Dates must be real ISO dates; nothing else is trusted."""
from datetime import date
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

LanguageCode = Literal["tamil", "english", "mixed"]

BLANK_WORDS = {"", "null", "none", "n/a", "na", "nil", "unknown", "not given", "not provided", "not stated", "-", "--", "—"}


def clean_text(value: Any) -> Any:
    """The model sometimes writes the word null or none instead of leaving a value out: that means missing."""
    return None if isinstance(value, str) and value.strip().lower() in BLANK_WORDS else value



def _iso_date(value: Any) -> Optional[str]:
    value = clean_text(value)
    if value in (None, ""):
        return None
    try:
        return date.fromisoformat(str(value)).isoformat()
    except ValueError as exc:
        raise ValueError("date must be a real date in YYYY-MM-DD format") from exc


class _Loose(BaseModel):
    """Extra keys from the model are ignored; the values we keep are still checked."""
    model_config = ConfigDict(extra="ignore")

    @model_validator(mode="before")
    @classmethod
    def blank_words_are_missing(cls, data: Any) -> Any:
        """Applies to every text, number and date field of every model: null, none, n/a ... mean "not given"."""
        if not isinstance(data, dict):
            return data
        cleaned = {}
        for key, value in data.items():
            if isinstance(value, list) and all(isinstance(item, str) for item in value):
                cleaned[key] = [item for item in value if clean_text(item) is not None]
            else:
                cleaned[key] = clean_text(value)
        return cleaned


class PartyFacts(_Loose):
    full_name: Optional[str] = Field(default=None, max_length=200)
    age: Optional[int] = Field(default=None, ge=0, le=120)
    address: Optional[str] = Field(default=None, max_length=1000)

    @field_validator("full_name", "address", mode="before")
    @classmethod
    def blank_is_missing(cls, value: Any) -> Any:
        value = clean_text(value)
        return None if isinstance(value, str) and not value.strip() else value


class MarriageFacts(_Loose):
    date: Optional[str] = None
    place: Optional[str] = Field(default=None, max_length=500)

    @field_validator("date", mode="before")
    @classmethod
    def check_date(cls, value: Any) -> Optional[str]:
        return _iso_date(value)


class ChildFacts(_Loose):
    name: Optional[str] = Field(default=None, max_length=200)
    date_of_birth: Optional[str] = None
    gender: Optional[str] = Field(default=None, max_length=30)

    @field_validator("date_of_birth", mode="before")
    @classmethod
    def check_date_of_birth(cls, value: Any) -> Optional[str]:
        return _iso_date(value)


class ExtractedFacts(_Loose):
    petition_type: Optional[str] = Field(default=None, max_length=200)
    jurisdiction: Optional[str] = Field(default=None, max_length=200)
    language: Optional[LanguageCode] = None
    petitioner: PartyFacts = Field(default_factory=PartyFacts)
    respondent: PartyFacts = Field(default_factory=PartyFacts)
    marriage: MarriageFacts = Field(default_factory=MarriageFacts)
    separation_date: Optional[str] = None
    children: list[ChildFacts] = Field(default_factory=list, max_length=20)
    grounds: list[str] = Field(default_factory=list, max_length=30)
    reliefs_sought: list[str] = Field(default_factory=list, max_length=30)
    grounds_facts_input: Optional[str] = Field(default=None, max_length=20000)
    missing_or_unclear_fields: list[str] = Field(default_factory=list, max_length=60)

    @field_validator("separation_date", mode="before")
    @classmethod
    def check_separation_date(cls, value: Any) -> Optional[str]:
        return _iso_date(value)

    @field_validator("language", mode="before")
    @classmethod
    def lower_language(cls, value: Any) -> Any:
        return value.strip().lower() if isinstance(value, str) and value.strip() else None

    @field_validator("petitioner", "respondent", "marriage", mode="before")
    @classmethod
    def null_object_is_empty(cls, value: Any) -> Any:
        return {} if value is None else value

    @field_validator("children", "grounds", "reliefs_sought", "missing_or_unclear_fields", mode="before")
    @classmethod
    def null_list_is_empty(cls, value: Any) -> Any:
        return [] if value is None else value
