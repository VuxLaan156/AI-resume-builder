"""OpenAI Responses transport shared by the AI services."""
import os
from pathlib import Path

import requests
from dotenv import dotenv_values

ENV_FILE = Path(__file__).resolve().parents[4] / "infrastructure" / ".env"


def request_text(payload: dict) -> str:
    key = os.environ.get("OPENAI_API_KEY") or dotenv_values(ENV_FILE).get("OPENAI_API_KEY")
    if not key:
        raise ValueError("Set OPENAI_API_KEY in infrastructure/.env or the environment")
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
