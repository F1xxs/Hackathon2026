import json
import re
from copy import deepcopy
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError


ModelT = TypeVar("ModelT", bound=BaseModel)
UNSUPPORTED_SCHEMA_KEYWORDS = {
    "default",
    "examples",
    "format",
    "maxItems",
    "maxLength",
    "minItems",
    "minLength",
    "pattern",
    "title",
}


class StructuredOutput:
    def response_format(self, model: type[BaseModel]) -> dict:
        return {
            "type": "json_schema",
            "json_schema": {
                "name": self._schema_name(model),
                "strict": True,
                "schema": self.schema(model),
            },
        }

    def schema(self, model: type[BaseModel]) -> dict:
        raw = model.model_json_schema()
        return self._normalize(raw, raw)

    def validate(self, content: str, model: type[ModelT]) -> ModelT:
        return model.model_validate_json(content)

    def repair_prompt(self, error: ValidationError) -> str:
        errors = [
            {
                "path": ".".join(str(part) for part in item["loc"]) or "<root>",
                "type": item["type"],
                "message": item["msg"],
            }
            for item in error.errors(include_input=False, include_context=False)
        ]
        return (
            "The previous response did not match the required JSON schema. "
            "Return the complete corrected JSON object with no Markdown. "
            "Validation errors: "
            + json.dumps(errors, ensure_ascii=True, separators=(",", ":"))
        )

    def _normalize(self, node: Any, root: dict) -> Any:
        if isinstance(node, list):
            return [self._normalize(item, root) for item in node]
        if not isinstance(node, dict):
            return node
        if "$ref" in node:
            resolved = self._resolve_ref(node["$ref"], root)
            merged = deepcopy(resolved)
            merged.update({key: value for key, value in node.items() if key != "$ref"})
            return self._normalize(merged, root)

        result = {
            key: self._normalize(value, root)
            for key, value in node.items()
            if key not in UNSUPPORTED_SCHEMA_KEYWORDS | {"$defs", "required"}
        }
        if result.get("type") == "object" or "properties" in result:
            properties = result.get("properties", {})
            result["required"] = list(properties)
            result["additionalProperties"] = False
        return result

    def _resolve_ref(self, ref: str, root: dict) -> dict:
        prefix = "#/$defs/"
        if not ref.startswith(prefix):
            raise ValueError(f"Unsupported schema reference: {ref}")
        return root["$defs"][ref.removeprefix(prefix)]

    def _schema_name(self, model: type[BaseModel]) -> str:
        return re.sub(r"(?<!^)(?=[A-Z])", "_", model.__name__).lower()
