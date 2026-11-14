"""Template names and versions. A variant is one template name; versions are numbered under it (1.0, 1.1, ...)."""
import re
import unicodedata
from typing import Optional

from app.petition.builder.identify import Identity


def slug(text: str, limit: int = 40) -> str:
    """Lower-case ASCII words joined by underscores; Tamil or other scripts fall back to an empty string."""
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", ascii_text.lower()).strip("_")[:limit].strip("_")


def base_name(identity: Identity) -> str:
    return f"{identity.state_code}_{identity.petition_type}_{identity.language}"


def next_version(version: str) -> str:
    """'1.2' -> '1.3', '1.2.1' -> '1.3'. The first version of anything is '1.0'."""
    parts = [int(p) for p in version.split(".")[:2] if p.isdigit()] or [1, 0]
    return f"{parts[0]}.{(parts[1] if len(parts) > 1 else 0) + 1}"


def resolve(decision: str, identity: Identity, base_template_name: Optional[str], base_version: Optional[str],
            variant_label: Optional[str], existing_names: set[str]) -> tuple[str, str]:
    """(template_name, version) for the lawyer's decision: new_version, new_variant or new_template."""
    if decision == "new_version" and base_template_name and base_version:
        return base_template_name, next_version(base_version)
    name = base_name(identity)
    if decision == "new_variant":
        name = f"{name}_{slug(variant_label or '') or 'variant'}"
    candidate, number = name, 2
    while candidate in existing_names:  # never reuse a name that belongs to another template
        candidate, number = f"{name}_{number}", number + 1
    return candidate[:119], "1.0"
