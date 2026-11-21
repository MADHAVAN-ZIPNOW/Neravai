"""Loads the versioned prompt templates from app/rag/prompts/<name>/<version>/ (plain files, kept out of the business logic).

A template is checked when it is loaded: the folder name must match the manifest, and each file must use exactly the placeholders the
manifest lists, so a typo fails at start-up and not in front of a client. Rendering fills every placeholder in ONE pass: a value that
itself contains "{{something}}" (a document, say) is never expanded again.
"""
import hashlib
import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Dict, Mapping

PROMPTS_DIR = Path(__file__).resolve().parent.parent / "prompts"
PLACEHOLDER = re.compile(r"\{\{([a-z_]+)\}\}")
SAFE_NAME = re.compile(r"^[a-z0-9][a-z0-9._-]*$")


class PromptError(ValueError):
    """A prompt template is missing or inconsistent."""


@dataclass(frozen=True)
class PromptTemplate:
    name: str
    version: str
    system: str
    user: str
    advice_policy: Mapping[str, str]
    languages: Mapping[str, str]
    content_hash: str  # of the manifest and both files: a trace says exactly which wording produced an answer
    tasks: Mapping[str, str] = field(default_factory=dict)  # task instructions, for templates that serve several tasks (query intelligence)

    def render_system(self, values: Mapping[str, str]) -> str:
        return fill(self.system, values)

    def render_user(self, values: Mapping[str, str]) -> str:
        return fill(self.user, values)


def placeholders_of(text: str) -> set:
    return set(PLACEHOLDER.findall(text))


def fill(template: str, values: Mapping[str, str]) -> str:
    needed = placeholders_of(template)
    if needed != set(values):
        raise PromptError(f"placeholders {sorted(needed)} do not match the values given {sorted(values)}")
    return PLACEHOLDER.sub(lambda match: str(values[match.group(1)]), template)


def _read(folder: Path, file_name: str) -> str:
    try:
        return (folder / file_name).read_text(encoding="utf-8")
    except OSError as error:
        raise PromptError(f"cannot read prompt file {file_name}") from error


@lru_cache(maxsize=16)
def _load(name: str, version: str, root: str) -> PromptTemplate:
    if not SAFE_NAME.match(name) or not SAFE_NAME.match(version):
        raise PromptError("prompt name and version may use only lower-case letters, digits, dot, dash and underscore")
    folder = Path(root) / name / version
    manifest_text = _read(folder, "manifest.json")
    try:
        manifest = json.loads(manifest_text)
    except json.JSONDecodeError as error:
        raise PromptError("manifest.json is not valid JSON") from error
    if manifest.get("name") != name or manifest.get("version") != version:
        raise PromptError("the manifest name and version do not match its folder")
    texts: Dict[str, str] = {part: _read(folder, file_name) for part, file_name in manifest["files"].items()}
    for part, expected in manifest["placeholders"].items():
        if placeholders_of(texts[part]) != set(expected):
            raise PromptError(f"the {part} template uses placeholders {sorted(placeholders_of(texts[part]))}, the manifest lists {sorted(expected)}")
    digest = hashlib.sha256((manifest_text + texts["system"] + texts["user"]).encode("utf-8")).hexdigest()[:16]
    return PromptTemplate(name=name, version=version, system=texts["system"], user=texts["user"],
                          advice_policy=manifest.get("advice_policy", {}), languages=manifest.get("answer_language", {}), content_hash=digest,
                          tasks=manifest.get("tasks", {}))


def load_prompt(name: str = "answer", version: str = "v1", root: Path = PROMPTS_DIR) -> PromptTemplate:
    return _load(name, version, str(root))
