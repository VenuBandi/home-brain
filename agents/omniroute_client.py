"""
OmniRoute client — unified interface to all 476 models via the local gateway.
Wraps the OpenAI-compatible API at http://127.0.0.1:20128.
All cloud agents use this; local-only agents use Ollama directly.
"""
from pathlib import Path
from openai import AsyncOpenAI
import os

OMNIROUTE_URL  = os.getenv("OMNIROUTE_URL", "http://127.0.0.1:20128/v1")
_KEY_FILE_1    = Path("~/.config/jarvis/omniroute_key").expanduser()
_KEY_FILE_2    = Path("~/.config/flightops/omniroute_key").expanduser()


def _get_key() -> str:
    env_key = os.environ.get("OMNIROUTE_KEY", "")
    if env_key:
        return env_key
    for f in (_KEY_FILE_1, _KEY_FILE_2):
        if f.exists():
            return f.read_text().strip()
    raise RuntimeError(
        "OmniRoute key not found. Set OMNIROUTE_KEY in .env or ensure "
        "~/.config/jarvis/omniroute_key exists."
    )


def get_client() -> AsyncOpenAI:
    return AsyncOpenAI(api_key=_get_key(), base_url=OMNIROUTE_URL)


async def chat(
    model: str,
    messages: list[dict],
    max_tokens: int = 400,
    temperature: float = 0.1,
) -> str:
    client = get_client()
    response = await client.chat.completions.create(
        model=model,
        messages=messages,
        max_tokens=max_tokens,
        temperature=temperature,
    )
    return response.choices[0].message.content or ""
