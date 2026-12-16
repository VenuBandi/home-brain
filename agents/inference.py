"""
Unified inference layer.
Default: OmniRoute, with Ollama fallback. LOCAL_INFERENCE_ONLY skips the gateway.
"""
import asyncio
import os
import httpx
import ollama as _ollama
from agents.omniroute_client import chat as _omniroute_chat
from agents.local_policy import local_inference_only, enforce_local_inference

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


async def local_chat(model: str, messages: list[dict], max_tokens: int = 400, temperature: float = .1):
    """Strict local HTTP transport; never inherit an outbound proxy configuration."""
    enforce_local_inference(model)
    async with httpx.AsyncClient(timeout=60,trust_env=False,follow_redirects=False) as client:
        response=await client.post(os.getenv("OLLAMA_HOST","http://127.0.0.1:11434").rstrip("/")+"/api/chat",
            json={"model":model,"messages":messages,"stream":False,
                  "options":{"temperature":temperature,"num_predict":max_tokens}})
        response.raise_for_status()
        return response.json()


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
    if not force_local and not local_inference_only():
        try:
            content = await _omniroute_chat(model, messages, max_tokens, temperature)
            if content and "no longer supported" not in content.lower():
                return content, f"omniroute:{model}"
        except Exception:
            pass

    # Fallback to Ollama
    local_model = os.getenv("LOCAL_FALLBACK_MODEL") or FALLBACK.get(model, "phi4:latest")
    enforce_local_inference(local_model)
    if local_inference_only():
        response=await local_chat(local_model,messages,max_tokens,temperature)
    else:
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
