"""
Unified inference layer.
Tries OmniRoute first (cloud, 476 models), falls back to Ollama (local, private).
This is the right architecture: cloud when available, local when not.
"""
import asyncio
import os
import ollama as _ollama
from agents.omniroute_client import chat as _omniroute_chat

# OmniRoute → Ollama fallback map
# Cloud models auto-upgrade when OmniRoute keys are refreshed; fallback keeps system running
FALLBACK = {
    # Gemini
    "gemini/gemini-3.8-flash":          "phi4:latest",
    # OpenAI / ChatGPT
    "openai/gpt-4o":                    "phi4:latest",
    "openai/gpt-4o-mini":               "nemotron-mini:latest",
    # NVIDIA Nemotron
    "nvidia/nemotron-3-ultra":          "deepseek-r1:14b",
    "cfp/nvidia/nemotron-3-120b-a12b":  "deepseek-r1:14b",
    # Muse (OpenCode)
    "oc/muse-spark-1.3":                "phi4:latest",
    # Antigravity (Gemini-based)
    "antigravity/gemini-3.8-flash-tiered": "phi4:latest",
    # Aug / Auggie
    "aug/sonnet4.6":                    "phi4:latest",
    "aug/gpt5.4-mini":                  "nemotron-mini:latest",
    # Auto routes
    "auto/best-fast":                   "nemotron-mini:latest",
    "auto/best-chat":                   "phi4:latest",
    "auto/best-reasoning":              "deepseek-r1:14b",
}


async def infer(
    model: str,
    messages: list[dict],
    max_tokens: int = 400,
    temperature: float = 0.1,
    force_local: bool = False,
) -> tuple[str, str]:
    """
    Returns (content, source) where source is 'omniroute' or 'ollama:<model>'.
    force_local=True skips OmniRoute entirely (privacy-sensitive paths).
    """
    if not force_local:
        try:
            content = await _omniroute_chat(model, messages, max_tokens, temperature)
            if content and "no longer supported" not in content.lower():
                return content, f"omniroute:{model}"
        except Exception:
            pass

    # Fallback to Ollama
    local_model = os.getenv("LOCAL_FALLBACK_MODEL") or FALLBACK.get(model, "phi4:latest")
    response = await asyncio.to_thread(
        _ollama.chat,
        model=local_model,
        messages=messages,
        options={"temperature": temperature, "num_predict": max_tokens},
    )
    content = response["message"]["content"]
    # Strip deepseek thinking tags
    if "<think>" in content:
        content = content.split("</think>")[-1].strip()
    return content, f"ollama:{local_model}"
