"""Plain data objects passed between the builder steps."""
from dataclasses import dataclass, field
from typing import Optional


@dataclass(frozen=True)
class Para:
    """One paragraph of the uploaded petition."""
    text: str
    page: int = 1
    centered: bool = False
    table: bool = False  # a row of a table, cells joined with ' | '


@dataclass
class ExtractedDocument:
    paras: list[Para]
    page_count: int
    method: str  # 'docx', 'pdf_text', 'pdf_ocr' or 'pdf_mixed'
    warnings: list[str] = field(default_factory=list)


@dataclass
class Segment:
    """A run of paragraphs that forms one section of the template."""
    section_id: str
    kind: str  # court_heading, party_block, title, details, clause, prayer, verification, documents, addresses, counsel, separate
    paras: list[Para]
    role: str = ""  # petitioner, respondent or ''
    heading: str = ""  # the section's human name


@dataclass
class RemovedFact:
    """A case-specific fact taken out of the petition. The real text is kept in memory only, for the leak check."""
    value: str
    kind: str
    variable: str
    page: int
    confidence: float
    section_id: str
    needs_confirmation: bool = False
    dropped: bool = False  # removed without a variable (phone numbers and the like are never rendered)


@dataclass
class Flag:
    """Something the lawyer must look at before approving."""
    severity: str  # 'info', 'warning' or 'blocker'
    code: str
    message: str
    section_id: Optional[str] = None


@dataclass
class TemplateSegment:
    """A section of the finished template, after facts are replaced by {{variables}}."""
    section_id: str
    name: str
    section_type: str
    text: str
    original_masked: str
    variables: list[str]
    required: bool = True
    confidence: float = 0.9
