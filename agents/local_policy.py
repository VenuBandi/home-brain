"""Explicit on-premises model routing, independent of a provider's display name."""
import os
import re


def local_inference_only():
    return os.getenv("LOCAL_INFERENCE_ONLY","").strip().lower() in {"1","true","yes","on"}


def enforce_local_inference(model: str):
    if not local_inference_only():
        return
    from speaker.schema import local_url
    local_url(os.getenv("OLLAMA_HOST","http://127.0.0.1:11434"))
    if re.search(r"(^|[:/\-])cloud($|[:/\-])",model.lower()):
        raise ValueError("LOCAL_INFERENCE_ONLY rejects Ollama cloud models")
