"""Pydantic v2 schemas for the petition-template JSON (version 1.2 shape) and the upload response."""
import uuid
from typing import Any, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, field_validator

SectionType = Literal["fixed_legal_text", "variable_text", "conditional_section", "optional_clause",
                      "ai_generated_section", "formatting_only", "remove"]
FieldType = Literal["text", "date", "number", "boolean", "enum", "address", "rich_text", "ai_generated",
                    "array", "json_array"]
TemplateStatus = Literal["draft", "ready_for_legal_review", "approved"]
Scalar = Union[bool, int, str]

# Item shapes for array fields, used when the uploaded JSON does not carry its own item_schema.
DEFAULT_ITEM_SCHEMAS: dict[str, dict[str, Any]] = {
    "children": {
        "name": {"type": "text", "required": True},
        "date_of_birth": {"type": "date", "required": True, "rule": "after marriage_date, not in the future"},
        "gender": {"type": "enum", "required": True, "values": ["male", "female"]},
    },
    "documents": {
        "serial_number": {"type": "number", "required": True, "rule": "starts at 1, no gaps"},
        "document_date": {"type": "date", "required": False},
        "document_name": {"type": "text", "required": True},
        "document_type": {"type": "enum", "required": True, "values": ["original", "certified_copy", "photocopy"]},
    },
}


class Strict(BaseModel):
    """No extra keys are allowed and text is never trimmed (legal wording is stored exactly)."""
    model_config = ConfigDict(extra="forbid")


class ValidationSummary(Strict):
    template_name: str
    previous_version: str
    final_version: str
    status: TemplateStatus
    is_valid: bool
    changes_made: list[str]
    errors_found: list[str]
    warnings: list[str]
    legal_review_required: bool
    legal_review_questions: list[str]


class TemplateMetadata(Strict):
    template_name: str = Field(pattern=r"^[a-z][a-z0-9_]{2,119}$")
    petition_type: str = Field(min_length=1)
    jurisdiction: str = Field(min_length=1)
    language: str = Field(min_length=1)
    version: str = Field(pattern=r"^\d+\.\d+(\.\d+)?$")
    status: TemplateStatus
    source_document_id: Optional[str] = None
    template_summary: str


class SectionCondition(Strict):
    condition_key: Optional[str] = None
    condition_operator: Optional[str] = None
    condition_value: Optional[Scalar] = None
    include_if_true: Optional[str] = None
    include_if_false: Optional[str] = None


class DocumentSection(Strict):
    section_id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    section_name: str = Field(min_length=1)
    section_order: int = Field(ge=1)
    section_type: SectionType
    original_text: str
    cleaned_template_text: str
    placeholders: list[str]
    is_required: bool
    condition: SectionCondition
    notes: Optional[str] = None


class DependsOn(Strict):
    field_key: Optional[str] = None
    operator: Optional[str] = None
    value: Optional[Scalar] = None


class TemplateFieldIn(Strict):
    field_key: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    field_label: str = Field(min_length=1)
    field_type: FieldType
    is_required: bool
    validation_rule: Optional[str] = None
    example_value: Optional[str] = None
    source: Optional[str] = None
    sensitive: bool
    depends_on: DependsOn
    item_schema: Optional[dict[str, Any]] = None

    @field_validator("field_type")
    @classmethod
    def array_means_json_array(cls, value: str) -> str:
        return "json_array" if value == "array" else value


class ConditionRule(Strict):
    condition_key: str
    condition_operator: str
    condition_value: Scalar
    include_section_id: str
    exclude_section_id: Optional[str] = None
    description: str


class AiSectionRuleIn(Strict):
    section_id: str
    section_name: str
    placeholder: str
    required_inputs: list[str]
    approved_clause_types: list[str]
    drafting_instructions: str
    must_not_include: list[str]
    validation_rules: list[str]
    requires_lawyer_approval: bool


class PiiItem(Strict):
    type: str
    original_value_masked: str
    replacement_placeholder: str
    location: str
    handling: str


class SeparateTemplate(Strict):
    template_name: str
    document_type: str
    reason: str
    source_section_ids: list[str]


class QualityChecks(Strict):
    all_placeholders_valid: bool
    duplicate_placeholders_found: list[str]
    missing_required_fields: list[str]
    unused_fields: list[str]
    ambiguous_conditions: list[str]
    unclassified_sections: list[str]
    date_conflicts: list[str]
    sensitive_allegations_control_present: bool
    legal_review_required: bool
    review_notes: Optional[str] = None


class TemplateDocument(Strict):
    validation_summary: ValidationSummary
    template_metadata: TemplateMetadata
    document_structure: list[DocumentSection] = Field(min_length=1)
    template_fields: list[TemplateFieldIn] = Field(min_length=1)
    conditional_logic: list[ConditionRule]
    ai_generated_sections: list[AiSectionRuleIn]
    pii_found: list[PiiItem]
    separate_templates: list[SeparateTemplate]
    quality_checks: QualityChecks


class CheckResult(BaseModel):
    check_name: str
    status: Literal["pass", "fail"]
    details: Optional[str] = None


class SaveResult(BaseModel):
    template_id: uuid.UUID
    template_name: str
    version: str
    status: TemplateStatus
    file_path: Optional[str]
    action: Literal["create", "update"]
    counts: dict[str, int]
