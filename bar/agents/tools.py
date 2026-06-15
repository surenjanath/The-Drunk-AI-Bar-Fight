"""Tools available to agents for grounding their ranting in real info.

Only real lookups: Wikipedia + DuckDuckGo. Output is returned as clean fact
text (no tool-name labels) so the model never reads source names aloud.
Degrades silently to "" when the network is unavailable.
"""

from __future__ import annotations

import logging

import requests

logger = logging.getLogger(__name__)

_TIMEOUT = (2.0, 6.0)
_UA = {"User-Agent": "DrunkBar/1.0"}


def wikipedia(query: str) -> str:
    try:
        search = requests.get(
            "https://en.wikipedia.org/w/api.php",
            params={"action": "query", "list": "search", "srsearch": query,
                    "format": "json", "srlimit": 1},
            timeout=_TIMEOUT, headers=_UA).json()
        hits = search.get("query", {}).get("search", [])
        if not hits:
            return ""
        title = hits[0]["title"]
        summary = requests.get(
            f"https://en.wikipedia.org/api/rest_v1/page/summary/{title}",
            timeout=_TIMEOUT, headers=_UA).json()
        return (summary.get("extract") or "")[:400]
    except (requests.RequestException, ValueError, KeyError):
        logger.info("wikipedia tool offline for %r", query)
        return ""


def web_search(query: str) -> str:
    try:
        data = requests.get(
            "https://api.duckduckgo.com/",
            params={"q": query, "format": "json", "no_html": 1},
            timeout=_TIMEOUT, headers=_UA).json()
        for key in ("AbstractText", "Answer", "Definition"):
            if data.get(key):
                return str(data[key])[:400]
        topics = data.get("RelatedTopics") or []
        if topics and isinstance(topics[0], dict):
            return str(topics[0].get("Text", ""))[:400]
    except (requests.RequestException, ValueError):
        logger.info("web_search tool offline for %r", query)
    return ""


TOOL_REGISTRY = {
    "wikipedia": wikipedia,
    "web_search": web_search,
}


def run_tools(tool_names: list, query: str) -> str:
    """Run an agent's tools; return clean fact text with NO source labels."""
    bits = []
    for name in tool_names or []:
        fn = TOOL_REGISTRY.get(name)
        if not fn:
            continue
        try:
            out = fn(query)
        except Exception:  # pragma: no cover - tools must never break a fight
            out = ""
        if out:
            bits.append("- " + out.strip())
    return "\n".join(bits)
