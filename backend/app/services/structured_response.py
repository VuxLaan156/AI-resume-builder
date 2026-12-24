import json
import os
from pathlib import Path

import requests
from dotenv import dotenv_values

DEFAULT_MODEL = "gpt-5.4-mini"
_ENV_FILE = Path(__file__).resolve().parents[3] / "infrastructure" / ".env"


def structured_response(*, name: str, instructions: str, inputs: list | dict,
                        schema: dict, model: str = DEFAULT_MODEL) -> str:
    key = os.environ.get("OPENAI_API_KEY") or dotenv_values(_ENV_FILE).get("OPENAI_API_KEY")
    if not key:
        raise ValueError("Set OPENAI_API_KEY in infrastructure/.env or the environment")

    # Strict structured output requires all properties, including nullable fields.
    for obj in [schema, *schema["$defs"].values()]:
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
    with requests.post(
        "https://api.openai.com/v1/responses",
        headers={"Authorization": f"Bearer {key}"},
        json=payload,
        timeout=(10, 180),
        allow_redirects=False,
    ) as response:
        response.raise_for_status()
        data = response.json()
    if not isinstance(data, dict) or data.get("status") != "completed":
        raise ValueError("Incomplete OpenAI response")
    try:
        content = "".join(
            part["text"]
            for message in data["output"] if message["type"] == "message"
            for part in message["content"] if part["type"] == "output_text"
        )
    except (KeyError, TypeError) as exc:
        raise ValueError("Invalid OpenAI response") from exc
    if not content:
        raise ValueError("OpenAI returned no output")
    return content
