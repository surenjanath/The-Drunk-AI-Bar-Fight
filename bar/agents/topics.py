"""Topic generation — AI-powered random topics with static fallback."""

from __future__ import annotations

import logging
import random
import re

from bar.agents.conversation import normalize_debate_topic

logger = logging.getLogger(__name__)

MAX_TOPIC_LEN = 120

TOPICS = [
    "Did humans actually land on the Moon?",
    "Is a hotdog a sandwich?",
    "Are birds real, or government drones?",
    "Will AI take over the world by next Tuesday?",
    "Is cereal a soup?",
    "Does pineapple belong on pizza?",
    "Is the Earth flat, round, or calzone-shaped?",
    "Could a medieval knight beat a modern boxer?",
    "Is water wet?",
    "Do fish know they're underwater?",
    "Are we living in a simulation?",
    "Is it acceptable to put ice in wine?",
    "Who would win: 100 ducks or 1 horse-sized duck?",
    "Is a taco technically a sandwich too?",
    "Did dinosaurs have feathers or scales?",
    "Is time travel already secretly happening?",
    "Should you wash your legs in the shower?",
    "Are ghosts just confused time travelers?",
    "Is the dress blue or gold?",
    "Can you trust a cat?",
]

_TOPIC_SYSTEM = (
    "You invent SHORT debate topics for drunk bar patrons. "
    "Funny, absurd, arguable. MAX 18 words. One question ending with ? "
    "No politics, tragedy, or hate."
)

_TOPIC_PROMPT = """Invent ONE new bar-fight question (max 18 words).
Absurd food takes, dumb science, pop culture, conspiracy bait.
{exclude_line}
Output ONLY the question. Keep it SHORT."""


def _clean_topic(raw: str) -> str:
    text = (raw or "").strip()
    text = re.sub(r"^[\d\.\)\-\*]+\s*", "", text)
    text = text.strip("\"'“”‘’` ")
    text = re.sub(r"\s{2,}", " ", text)
    if text and not text.endswith("?"):
        text = text.rstrip(".!") + "?"
    return normalize_debate_topic(text[:MAX_TOPIC_LEN])


def random_topic(exclude: str = "") -> str:
    pool = [t for t in TOPICS if t != exclude] or TOPICS
    return random.choice(pool)


def generate_random_topic(exclude: str = "") -> dict:
    from bar.agents import ollama_client

    if not ollama_client.is_online():
        topic = random_topic(exclude=exclude)
        return {"topic": topic, "source": "static", "ai": False}

    exclude_line = (
        f"Do NOT repeat: {exclude}" if exclude else ""
    )
    prompt = _TOPIC_PROMPT.format(exclude_line=exclude_line)
    try:
        raw = ollama_client.generate(
            prompt, system=_TOPIC_SYSTEM, temperature=1.0, max_tokens=40)
        topic = _clean_topic(raw)
        if len(topic) < 12:
            raise ValueError("topic too short")
        if exclude and topic.lower() == exclude.lower():
            raise ValueError("duplicate topic")
        return {"topic": topic, "source": "ollama", "ai": True}
    except Exception as exc:
        logger.info("AI topic generation failed (%s); using static bank.", exc)
        return {
            "topic": random_topic(exclude=exclude),
            "source": "static",
            "ai": False,
        }
