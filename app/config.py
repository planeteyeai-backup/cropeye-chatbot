
# app/config.py


import os
import httpx
from dotenv import load_dotenv

load_dotenv()

# ------------------------------
# HF CONFIG
# ------------------------------
HF_TOKEN = os.getenv("HF_TOKEN")
HF_CHAT_COMPLETIONS_URL = os.getenv(
    "HF_CHAT_COMPLETIONS_URL",
    "https://router.huggingface.co/v1/chat/completions",
)

# QWEN_INTENT_MODEL = os.getenv("QWEN_INTENT_MODEL", "Qwen/Qwen3-235B-A22B")
QWEN_INTENT_MODEL = os.getenv("QWEN_INTENT_MODEL", "Qwen/Qwen2.5-3B-Instruct")
LLAMA_RESPONSE_MODEL = os.getenv(
    "LLAMA_RESPONSE_MODEL",
    "meta-llama/Meta-Llama-3.1-8B-Instruct",
)


def _require_hf_token() -> str:
    if not HF_TOKEN:
        raise RuntimeError("HF_TOKEN is missing.")
    return HF_TOKEN


# ------------------------------
# INTENT MODEL (API — Qwen)
# ------------------------------
async def call_intent_llm(prompt: str) -> str:
    token = _require_hf_token()

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }

    payload = {
        "model": QWEN_INTENT_MODEL,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": float(os.getenv("QWEN_TEMPERATURE", "0")),
    }

    async with httpx.AsyncClient(timeout=120.0) as client:
        response = await client.post(HF_CHAT_COMPLETIONS_URL, headers=headers, json=payload)
        response.raise_for_status()
        data = response.json()

    content = data.get("choices", [{}])[0].get("message", {}).get("content", "")

    if not content.strip():
        raise RuntimeError("Intent response empty")

    return content.strip()

# ------------------------------
# RESPONSE MODEL (API — Llama 3.1 8B Instruct)
# ------------------------------
async def call_response_llm(prompt: str) -> str:
    token = _require_hf_token()
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": LLAMA_RESPONSE_MODEL,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": float(os.getenv("LLAMA_TEMPERATURE", "0.2")),
        "max_tokens": int(os.getenv("LLAMA_MAX_TOKENS", "1024")),
    }

    async with httpx.AsyncClient(timeout=120.0) as client:
        response = await client.post(HF_CHAT_COMPLETIONS_URL, headers=headers, json=payload)
        response.raise_for_status()
        data = response.json()

    content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
    if not isinstance(content, str) or not content.strip():
        raise RuntimeError("Llama response was empty or invalid.")
    return content.strip()


# ------------------------------
# DEFAULT WRAPPER
# ------------------------------
async def call_llm(prompt: str) -> str:
    return await call_response_llm(prompt)
