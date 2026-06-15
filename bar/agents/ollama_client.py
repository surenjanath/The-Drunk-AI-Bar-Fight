"""Minimal local Ollama HTTP client (chat completions).

This is the sole source of dialogue. If the endpoint is unreachable, callers
get LLMUnavailableError and the brawl stops with a clear message (no fallback).
"""

from __future__ import annotations

import logging

import requests
from django.conf import settings

logger = logging.getLogger(__name__)

_CONNECT_TIMEOUT = 1.0


class LLMUnavailableError(Exception):
    """Raised when the local Ollama endpoint cannot serve a request."""


def _base_url() -> str:
    from bar.services.config import runtime_config
    return runtime_config().ollama_base_url.rstrip("/")


def _model() -> str:
    from bar.services.config import runtime_config
    return runtime_config().ollama_model


def is_online(timeout: float = 2.0) -> bool:
    try:
        resp = requests.get(f"{_base_url()}/api/tags",
                            timeout=(_CONNECT_TIMEOUT, timeout))
        return resp.ok
    except requests.RequestException:
        return False


def _chat_payload(messages: list[dict], *, model: str | None = None,
                  temperature: float = 0.9, max_tokens: int = 400,
                  json_mode: bool = False) -> dict:
    payload = {
        "model": model or _model(),
        "messages": messages,
        "stream": False,
        "keep_alive": getattr(settings, "OLLAMA_KEEP_ALIVE", "15m"),
        "options": {"temperature": temperature, "num_predict": max_tokens},
    }
    if json_mode:
        payload["format"] = "json"
    return payload


def chat(messages: list[dict], *, model: str | None = None,
         temperature: float = 0.9, max_tokens: int = 400,
         json_mode: bool = False) -> str:
    """Multi-turn chat completion — better for conversational continuity."""
    payload = _chat_payload(messages, model=model, temperature=temperature,
                            max_tokens=max_tokens, json_mode=json_mode)
    timeout = getattr(settings, "OLLAMA_GENERATE_TIMEOUT", 120)
    try:
        resp = requests.post(f"{_base_url()}/api/chat", json=payload,
                             timeout=(_CONNECT_TIMEOUT, float(timeout)))
        resp.raise_for_status()
    except requests.RequestException as exc:
        raise LLMUnavailableError(str(exc)) from exc
    data = resp.json()
    return (data.get("message") or {}).get("content", "").strip()


def generate(prompt: str, system: str = "", *, model: str | None = None,
             temperature: float = 0.9, max_tokens: int = 400,
             json_mode: bool = False) -> str:
    """Single-shot chat completion against Ollama."""
    messages = (
        ([{"role": "system", "content": system}] if system else [])
        + [{"role": "user", "content": prompt}]
    )
    return chat(messages, model=model, temperature=temperature,
                max_tokens=max_tokens, json_mode=json_mode)
