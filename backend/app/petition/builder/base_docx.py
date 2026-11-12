"""A blank A4 Word file used as the style base of a built template. It is made from scratch, never copied from the
uploaded petition, so no letterhead, author or header text from the source can end up in a template."""
import io

from docx import Document
from docx.shared import Cm


def blank_base_docx() -> bytes:
    document = Document()
    for section in document.sections:
        section.page_width, section.page_height = Cm(21.0), Cm(29.7)
    document.core_properties.author = "Lawyer AI template builder"
    document.core_properties.title = "Petition template base"
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()
