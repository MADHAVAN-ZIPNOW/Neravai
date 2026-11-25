"""One place that decides WHICH provider and model each AI feature uses, and whether it may search the web. Claude is the default for everything that
generates text: RAG answers, chat, petition drafting and template creation.

Environment (every variable is optional):
  AI_LLM_PROVIDER      claude (default; the subscription login) | claude_api               shared default for all features below
  AI_LLM_MODEL         a Claude model id, for example claude-opus-5-5                      shared default model
  AI_MODEL_ALIASES     JSON {"alias": "model-id", ...} for the model pickers; default sonnet / opus / haiku
  <FEATURE>_LLM_PROVIDER, <FEATURE>_LLM_MODEL   override the shared value for one feature; FEATURE is RAG, CHAT, PETITION, TEMPLATE or KG
  <FEATURE>_WEB_SEARCH on | off | auto   (CHAT and PETITION: on, TEMPLATE: off, RAG: auto: only when the question needs current information)
Older names still work: PETITION_CLAUDE_MODEL, KG_CLAUDE_MODEL, RAG_CLAUDE_MODEL.

The embedding model is NOT configured here: it is used only for dense retrieval and never writes an answer. BM25 and the knowledge graph use no model at all.
This module holds the only default model id in the code base (DEFAULT_CLAUDE_MODEL); change it, or set AI_LLM_MODEL, and every feature follows."""
import json
import os
import re
from typing import Dict, Optional

DEFAULT_PROVIDER = "claude"
DEFAULT_CLAUDE_MODEL = "claude-opus-5-5"
DEFAULT_ALIASES = {"sonnet": "claude-sonnet-5-5", "opus": "claude-opus-5-5", "haiku": "claude-haiku-5-5"}
PROVIDERS = ("claude", "claude_api")
MODEL_ID = re.compile(r"^claude-[a-z0-9-]{3,60}$")
WEB_DEFAULTS = {"CHAT": "on", "PETITION": "on", "TEMPLATE": "off", "RAG": "auto"}
LEGACY_MODEL_VARS = {"PETITION": "PETITION_CLAUDE_MODEL", "KG": "KG_CLAUDE_MODEL", "RAG": "RAG_CLAUDE_MODEL"}
OFF = ("0", "false", "no", "off")
ON = ("1", "true", "yes", "on")


def _env(name: str) -> str:
    return (os.environ.get(name) or "").strip()


def is_model_id(value: str) -> bool:
    return bool(MODEL_ID.match(value or ""))


def aliases() -> Dict[str, str]:
    """alias -> model id for the pickers. AI_MODEL_ALIASES (a JSON object) replaces the defaults; an entry that is not a valid model id is ignored."""
    raw = _env("AI_MODEL_ALIASES")
    if not raw:
        return dict(DEFAULT_ALIASES)
    try:
        data = json.loads(raw)
        chosen = {str(k): v for k, v in data.items() if isinstance(v, str) and is_model_id(v)} if isinstance(data, dict) else {}
    except ValueError:
        chosen = {}
    return chosen or dict(DEFAULT_ALIASES)


def provider_for(feature: str) -> str:
    """claude unless the feature (or the shared setting) names another known provider."""
    for name in (f"{feature}_LLM_PROVIDER", "AI_LLM_PROVIDER"):
        value = _env(name).lower()
        if value in PROVIDERS:
            return value
    return DEFAULT_PROVIDER


def model_for(feature: str) -> str:
    """The Claude model id for a feature: its own setting, then the shared one, then the default. A value that is not a Claude model id is ignored."""
    for name in (f"{feature}_LLM_MODEL", LEGACY_MODEL_VARS.get(feature, ""), "AI_LLM_MODEL"):
        value = _env(name) if name else ""
        if is_model_id(value):
            return value
    return DEFAULT_CLAUDE_MODEL


def resolve_choice(choice: Optional[str]) -> Optional[str]:
    """A user's pick (an alias such as 'sonnet', or a full model id) -> a model id; anything else -> None (the caller then uses the default)."""
    if not choice:
        return None
    table = aliases()
    if choice in table:
        return table[choice]
    return choice if is_model_id(choice) else None


def web_search_mode(feature: str) -> str:
    """'on', 'off' or 'auto' for a feature (true/false are accepted for on/off)."""
    value = _env(f"{feature}_WEB_SEARCH").lower()
    if value in OFF:
        return "off"
    if value in ON:
        return "on"
    if value == "auto":
        return "auto"
    return WEB_DEFAULTS.get(feature, "off")


def web_search_enabled(feature: str) -> bool:
    """For a feature that either searches or does not (chat, petition, template): is it on? 'auto' counts as on."""
    return web_search_mode(feature) != "off"
