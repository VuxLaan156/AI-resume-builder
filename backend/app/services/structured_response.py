"""Prepare strict JSON requests independently of task-specific prompts."""
import json
from copy import deepcopy

from .rag.llm import request_text

DEFAULT_MODEL = "gpt-5.4-mini"


def structured_response(*, name: str, instructions: str, inputs: list | dict,
                        schema: dict, model: str = DEFAULT_MODEL) -> str:
    schema = deepcopy(schema)
    # Strict structured output requires all properties, including nullable fields.
    for obj in [schema, *schema.get("$defs", {}).values()]:
        if "properties" in obj:
            obj["required"] = list(obj["properties"])
            for field in obj["properties"].values():
                field.pop("default", None)
    payload = {
        "model": model, "store": False,
        "instructions": instructions, "input": json.dumps(inputs, ensure_ascii=False),
        "text": {"format": {"type": "json_schema", "name": name,
                            "strict": True, "schema": schema}},
        "max_output_tokens": 8192,
    }
    return request_text(payload)
