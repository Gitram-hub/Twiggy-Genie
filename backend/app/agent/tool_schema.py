"""Validation for the JSON Schema vocabulary emitted by Twiggy's FastMCP tools."""

import re

TYPES = {
    "object": (dict,),
    "array": (list,),
    "string": (str,),
    "integer": (int,),
    "number": (int, float),
    "boolean": (bool,),
    "null": (type(None),),
}
ANNOTATIONS = {"title", "description", "default", "examples"}


class ToolSchema:
    def __init__(self, schema):
        self.schema = schema
        self.check(schema)

    @classmethod
    def check(cls, schema):
        supported = ANNOTATIONS | {
            "type",
            "properties",
            "required",
            "anyOf",
            "items",
            "enum",
            "const",
            "additionalProperties",
            "minimum",
            "maximum",
            "exclusiveMinimum",
            "exclusiveMaximum",
            "minLength",
            "maxLength",
            "pattern",
            "minItems",
            "maxItems",
        }
        if set(schema) - supported or (
            schema.get("type") and schema["type"] not in TYPES
        ):
            raise ValueError("Unsupported MCP tool schema")
        children = list(schema.get("properties", {}).values()) + schema.get("anyOf", [])
        if "items" in schema:
            children.append(schema["items"])
        for child in children:
            cls.check(child)

    def is_valid(self, value):
        return self.matches(value, self.schema)

    @classmethod
    def matches(cls, value, schema):
        kind = schema.get("type")
        if kind and type(value) not in TYPES[kind]:
            return False
        if "enum" in schema and value not in schema["enum"]:
            return False
        if "const" in schema and value != schema["const"]:
            return False
        if "anyOf" in schema and not any(
            cls.matches(value, item) for item in schema["anyOf"]
        ):
            return False
        if kind == "object":
            properties = schema.get("properties", {})
            return set(schema.get("required", [])) <= value.keys() and all(
                key in properties and cls.matches(item, properties[key])
                for key, item in value.items()
            )
        if kind == "array":
            return schema.get("minItems", 0) <= len(value) <= schema.get(
                "maxItems", len(value)
            ) and all(cls.matches(item, schema.get("items", {})) for item in value)
        if kind == "string":
            return schema.get("minLength", 0) <= len(value) <= schema.get(
                "maxLength", len(value)
            ) and (
                "pattern" not in schema
                or re.search(schema["pattern"], value) is not None
            )
        if kind in {"number", "integer"}:
            return (
                schema.get("minimum", value) <= value <= schema.get("maximum", value)
                and (
                    "exclusiveMinimum" not in schema
                    or value > schema["exclusiveMinimum"]
                )
                and (
                    "exclusiveMaximum" not in schema
                    or value < schema["exclusiveMaximum"]
                )
            )
        return True
