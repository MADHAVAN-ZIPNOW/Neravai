"""A tiny JSON-schema checker for the few keywords the RAG answer schema uses (type, enum, required, properties, additionalProperties, items,
minItems, maxItems, minLength, maxLength). It exists so the tests need no extra package; it returns the list of problems found."""
from typing import Any, List

TYPES = {"object": dict, "array": list, "string": str, "integer": int, "number": (int, float), "boolean": bool}


def errors(schema: dict, value: Any, path: str = "$") -> List[str]:
    found: List[str] = []
    kind = schema.get("type")
    if kind and not isinstance(value, TYPES[kind]):
        return [f"{path}: expected {kind}"]
    if "enum" in schema and value not in schema["enum"]:
        found.append(f"{path}: not in enum")
    if isinstance(value, str):
        if len(value) < schema.get("minLength", 0):
            found.append(f"{path}: too short")
        if len(value) > schema.get("maxLength", 10 ** 9):
            found.append(f"{path}: too long")
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0) or len(value) > schema.get("maxItems", 10 ** 9):
            found.append(f"{path}: wrong item count")
        for index, element in enumerate(value):
            found += errors(schema.get("items", {}), element, f"{path}[{index}]")
    if isinstance(value, dict):
        found += [f"{path}.{name}: required" for name in schema.get("required", []) if name not in value]
        properties = schema.get("properties", {})
        if schema.get("additionalProperties") is False:
            found += [f"{path}.{name}: not allowed" for name in value if name not in properties]
        for name, sub in properties.items():
            if name in value:
                found += errors(sub, value[name], f"{path}.{name}")
    return found


def is_valid(schema: dict, value: Any) -> bool:
    return not errors(schema, value)
