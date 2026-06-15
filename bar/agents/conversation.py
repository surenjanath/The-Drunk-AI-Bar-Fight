"""Conversation state — stances, reply threading, and smart speaker selection.

Tracks who is arguing with whom so each LLM turn responds to the *actual*
previous line instead of talking past each other. No canned dialogue.
"""

from __future__ import annotations

import random
import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from bar.models import Agent

# How many recent agent lines to keep in the Ollama chat history.
HISTORY_WINDOW = 10

# Base chance someone cuts in; bumped when the last line was spicy or long.
INTERRUPT_BASE = 0.22
INTERRUPT_MAX = 0.48

_BARTENDER_PING = re.compile(
    r"\b(bartender|barkeep|bar\s*keep|behind the bar)\b|"
    r"\b(hey|yo|listen)\s+(bar|barkeep|bartender)\b|"
    r"\b(ask|tell)\s+(the\s+)?bartender\b",
    re.IGNORECASE,
)

_LOOP_STOP = {
    "would", "could", "should", "about", "their", "there", "these", "those",
    "really", "actually", "still", "insist", "based", "what", "when", "with",
    "from", "they", "them", "that", "this", "your", "have", "just", "like",
    "said", "says", "tell", "told", "even", "talk", "talking", "think", "know",
    "fuck", "bullshit", "seriously", "dumb", "dumbest", "whole", "thing",
}


def short_topic(topic: str) -> str:
    t = (topic or "this").strip().rstrip("?.!").lower()
    for p in ("did ", "is ", "are ", "will ", "does ", "can ", "should ",
              "could ", "who would win: ", "who ", "do ", "if "):
        if t.startswith(p):
            t = t[len(p):]
            break
    return (t[:60] or "this").strip()


def topic_anchor(topic: str) -> str:
    """Short fight premise for prompts — never cut mid-word like the UI banner."""
    t = (topic or "").strip()
    if len(t) <= 110:
        return t
    for sep in (", would ", ", should ", ", could ", " — ", " - ", ", if "):
        idx = t.find(sep)
        if 40 < idx < 130:
            return t[: idx + len(sep)].strip().rstrip(",") + "?"
    cut = t[:115].rsplit(" ", 1)[0]
    return (cut or t[:110]).rstrip(",") + "?"


def normalize_debate_topic(topic: str) -> str:
    """Store/display topics at a sane length."""
    t = re.sub(r"\s{2,}", " ", (topic or "").strip())
    if len(t) <= 240:
        return t
    return topic_anchor(t)[:240]


def init_state(roster, topic: str, *, max_turns: int = 12) -> dict:
    """Assign stances and seed per-agent conversation tracking."""
    sides = ["YES", "NO"]
    random.shuffle(sides)
    stances: dict[str, str] = {}
    speak_counts: dict[str, int] = {}
    moods: dict[str, str] = {}
    i = 0
    for a in roster:
        speak_counts[a.slug] = 0
        moods[a.slug] = "heated"
        if a.archetype == "aggressive":
            stances[a.slug] = sides[0]
        elif a.archetype == "reasonable":
            stances[a.slug] = sides[1]
        elif a.archetype == "dumb":
            stances[a.slug] = random.choice([sides[0], sides[1], "MAYBE"])
        else:
            stances[a.slug] = sides[i % 2]
        i += 1
    opener = random.choice(list(roster)) if roster else None
    return {
        "stances": stances,
        "moods": moods,
        "topic": topic,
        "topic_anchor": topic_anchor(topic),
        "topic_setter_slug": opener.slug if opener else None,
        "topic_setter_name": opener.display_name if opener else None,
        "roster_names": [a.display_name for a in roster],
        "speak_counts": speak_counts,
        "turn_count": 0,
        "max_turns": max_turns,
        "off_topic_streak": 0,
        "last_agent_slug": None,
        "last_agent_name": None,
        "last_agent_line": None,
        "last_speaker_slug": None,
        "last_audience_comment": None,
        "bartender_pinged": False,
        "bartender_question": None,
        "heat": 0,
    }


def bartender_addressed(dialogue: str) -> bool:
    """True when a barfly yells at or asks the bartender."""
    return bool(_BARTENDER_PING.search(dialogue or ""))


def record_turn(state: dict, agent: "Agent | None", payload: dict,
                *, interrupt: bool = False) -> None:
    """Update tracking after an agent speaks."""
    if agent is None:
        return
    state["turn_count"] = state.get("turn_count", 0) + 1
    state["speak_counts"][agent.slug] = state["speak_counts"].get(agent.slug, 0) + 1
    state["last_agent_slug"] = agent.slug
    state["last_agent_name"] = agent.display_name
    state["last_agent_line"] = payload.get("dialogue", "")
    state["last_speaker_slug"] = agent.slug
    state["last_audience_comment"] = None

    dialogue = payload.get("dialogue", "")
    if bartender_addressed(dialogue):
        state["bartender_pinged"] = True
        state["bartender_question"] = dialogue.strip()[:200]

    from bar.services.schema import line_matches_topic
    anchor = state.get("topic_anchor", "")
    if line_matches_topic(payload.get("dialogue", ""), anchor):
        state["off_topic_streak"] = 0
    else:
        state["off_topic_streak"] = state.get("off_topic_streak", 0) + 1

    moods = state.setdefault("moods", {})
    heat_now = state.get("heat", 0)
    if heat_now >= 60:
        moods[agent.slug] = "wasted"
    elif heat_now >= 35:
        moods[agent.slug] = "heated"

    bump = 6 + (payload.get("slur_level") or 0)
    if interrupt:
        bump += 12
    if payload.get("physical_action") in ("table_slam", "throw_chair", "fists_up"):
        bump += 8
    state["heat"] = min(100, state.get("heat", 0) + bump)


def record_audience(state: dict, comment: str) -> None:
    state["last_audience_comment"] = comment.strip()[:200]
    state["heat"] = min(100, state.get("heat", 0) + 10)


def last_agent_turn(transcript: list) -> dict | None:
    """Most recent non-system line from a barfly."""
    for t in reversed(transcript or []):
        if not t.get("is_system"):
            return t
    return None


def last_any_turn(transcript: list) -> dict | None:
    if transcript:
        return transcript[-1]
    return None


def _line_keywords(line: str) -> set[str]:
    words = re.findall(r"[a-z]{4,}", (line or "").lower())
    return {w for w in words if w not in _LOOP_STOP}


def detect_argument_loop(transcript: list, *, window: int = 4) -> tuple[bool, str]:
    """True when the last few barfly lines keep hammering the same words."""
    agent_lines = [
        t for t in (transcript or [])
        if not t.get("is_system") and (t.get("dialogue") or "").strip()
    ][-window:]
    if len(agent_lines) < 3:
        return False, ""

    keys = [_line_keywords(t.get("dialogue", "")) for t in agent_lines]
    if not keys[-1]:
        return False, ""

    overlap_2 = keys[-1] & keys[-2]
    overlap_3 = overlap_2 & keys[-3] if len(keys) >= 3 else set()
    if len(overlap_3) >= 2:
        return True, ", ".join(sorted(overlap_3)[:4])
    if len(overlap_2) >= 3:
        return True, ", ".join(sorted(overlap_2)[:4])

    # Same two people ping-ponging without a third voice.
    if len(agent_lines) >= 4:
        names = [t.get("display_name") for t in agent_lines[-4:]]
        if len(set(names[-2:])) == 1 and len(set(names)) == 2:
            return True, "same back-and-forth"

    return False, ""


def count_recent_greg(transcript: list, *, window: int = 6) -> int:
    return sum(
        1 for t in (transcript or [])[-window:]
        if "greg" in (t.get("dialogue") or "").lower()
    )


def greg_saturated(transcript: list) -> bool:
    return count_recent_greg(transcript) >= 2


def _recent_non_aggressive_streak(roster, transcript: list) -> int:
    """How many consecutive barfly turns since aggressive last spoke."""
    aggressive = {a.display_name for a in roster if a.archetype == "aggressive"}
    streak = 0
    for t in reversed(transcript or []):
        if t.get("is_system"):
            continue
        name = t.get("display_name")
        if name in aggressive:
            break
        streak += 1
    return streak


def current_beat(turn_count: int, max_turns: int = 12) -> str:
    """Five-beat argument arc for prompts and UI."""
    if turn_count <= 0:
        return "opening"
    pct = turn_count / max(max_turns, 1)
    if pct < 0.2:
        return "opening"
    if pct < 0.45:
        return "clash"
    if pct < 0.7:
        return "escalate"
    if pct < 0.9:
        return "climax"
    return "last_call"


def detect_drifting(transcript: list, anchor: str) -> tuple[bool, str]:
    """True when the last two barfly lines missed topic keywords."""
    from bar.services.schema import line_matches_topic, topic_keywords

    agent_lines = [
        t for t in (transcript or [])
        if not t.get("is_system") and (t.get("dialogue") or "").strip()
    ][-2:]
    if len(agent_lines) < 2:
        return False, ""

    missed = [
        t for t in agent_lines
        if not line_matches_topic(t.get("dialogue", ""), anchor)
    ]
    if len(missed) < 2:
        return False, ""

    topic_keys = set(topic_keywords(anchor))
    stray: set[str] = set()
    for t in missed:
        for w in re.findall(r"[a-z]{4,}", (t.get("dialogue") or "").lower()):
            if w not in topic_keys and w not in _LOOP_STOP:
                stray.add(w)
    return True, ", ".join(sorted(stray)[:4]) or "side tangent"


def _find_ally(roster, agent: "Agent", stances: dict) -> str | None:
    mine = stances.get(agent.slug)
    if not mine:
        return None
    for a in roster:
        if a.slug != agent.slug and stances.get(a.slug) == mine:
            return a.display_name
    return None


def _stance_label(stance: str | None) -> str:
    return {"YES": "thinks it's TRUE", "NO": "thinks it's FALSE",
            "MAYBE": "can't make up their mind"}.get(stance or "", stance or "")


def build_reply_context(agent: "Agent", state: dict, transcript: list,
                        *, interrupting: bool, roster=None) -> dict:
    """Everything the prompt needs to keep the thread coherent."""
    last = last_any_turn(transcript)
    last_agent = last_agent_turn(transcript)
    opening = not transcript

    reply_target = None
    reply_line = None
    bartender_just_spoke = False
    prior_target = None
    prior_line = None

    react_to_bartender = False
    if last and last.get("is_system"):
        bartender_just_spoke = True
        bart_line = last.get("dialogue", "")
        bart_name = last.get("display_name", "The Bartender")
        if last_agent:
            prior_target = last_agent.get("display_name")
            prior_line = last_agent.get("dialogue", "")
            # Sometimes answer the bartender when he butts in.
            if bart_line and random.random() < 0.35:
                reply_target = bart_name
                reply_line = bart_line
                react_to_bartender = True
            else:
                reply_target = prior_target
                reply_line = prior_line
        else:
            reply_target = last.get("display_name")
            reply_line = last.get("dialogue", "")
    elif last:
        reply_target = last.get("display_name")
        reply_line = last.get("dialogue", "")

    stances = state.get("stances", {})
    anchor = state.get("topic_anchor", "")
    max_turns = state.get("max_turns", 12)
    tc = state.get("turn_count", 0)
    beat = current_beat(tc, max_turns)
    heat = state.get("heat", 0)
    states_topic = (
        opening and agent.slug == state.get("topic_setter_slug")
    )
    follows_opener = (not opening and tc == 1 and last_agent is not None)

    looping, loop_words = detect_argument_loop(transcript)
    greg_recent = count_recent_greg(transcript)
    drifting, stray_words = detect_drifting(transcript, anchor)

    concession_target = None
    alliance_with = None
    if not opening and reply_target and tc >= 2:
        if random.random() < 0.08 + heat / 500:
            concession_target = reply_target
        if roster and random.random() < 0.06 + heat / 600:
            ally_name = _find_ally(roster, agent, stances)
            if ally_name and ally_name != reply_target:
                alliance_with = ally_name

    return {
        "opening": opening,
        "interrupting": interrupting,
        "your_name": agent.display_name,
        "your_stance": stances.get(agent.slug),
        "your_mood": state.get("moods", {}).get(agent.slug, "heated"),
        "reply_target": reply_target,
        "reply_line": reply_line,
        "prior_target": prior_target,
        "prior_line": prior_line,
        "bartender_just_spoke": bartender_just_spoke,
        "react_to_bartender": react_to_bartender,
        "audience_comment": state.get("last_audience_comment"),
        "beat": beat,
        "heat": heat,
        "turn_count": tc,
        "topic_anchor": anchor,
        "states_topic": states_topic,
        "follows_opener": follows_opener,
        "topic_setter_name": state.get("topic_setter_name"),
        "argument_loop": looping,
        "loop_words": loop_words,
        "greg_recent": greg_recent,
        "greg_saturated": greg_saturated(transcript),
        "drifting": drifting,
        "stray_words": stray_words,
        "off_topic_streak": state.get("off_topic_streak", 0),
        "concession_target": concession_target,
        "alliance_with": alliance_with,
    }


def roster_stance_lines(roster, state: dict) -> list[str]:
    """Human-readable who's-on-which-side for the prompt."""
    stances = state.get("stances", {})
    lines = []
    for a in roster:
        label = _stance_label(stances.get(a.slug))
        if label:
            lines.append(f"  - {a.display_name}: {label}")
    return lines


def should_interrupt(state: dict, transcript: list) -> bool:
    """Decide if someone should cut in — not pure random."""
    last = last_any_turn(transcript)
    if not last or not transcript:
        return False
    if last.get("is_system"):
        return False  # don't interrupt the bartender/audience relay

    chance = INTERRUPT_BASE
    heat = state.get("heat", 0)
    chance += heat / 250  # up to ~+0.4 at max heat, capped below

    line = last.get("dialogue") or ""
    if len(line) > 120:
        chance += 0.08
    if "?" in line:
        chance += 0.06
    if last.get("physical_action") in ("table_slam", "throw_chair", "point_finger"):
        chance += 0.1

    return random.random() < min(INTERRUPT_MAX, chance)


def pick_responder(roster: list["Agent"], state: dict, transcript: list,
                   *, interrupting: bool) -> "Agent":
    """Choose who speaks next so the argument feels like a real conversation."""
    if not roster:
        raise ValueError("empty roster")

    last = last_any_turn(transcript)
    last_agent = last_agent_turn(transcript)
    stances = state.get("stances", {})
    counts = state.get("speak_counts", {})

    if not transcript:
        setter_slug = state.get("topic_setter_slug")
        if setter_slug:
            for a in roster:
                if a.slug == setter_slug:
                    return a
        return random.choice(roster)

    last_slug = state.get("last_speaker_slug")
    if not last_slug and last_agent:
        for a in roster:
            if a.display_name == last_agent.get("display_name"):
                last_slug = a.slug
                break

    candidates = [a for a in roster if a.slug != last_slug]
    if not candidates:
        candidates = list(roster)

    turn_count = state.get("turn_count", 0)
    aggressive = next((a for a in roster if a.archetype == "aggressive"), None)
    agg_spoken = counts.get(aggressive.slug, 0) if aggressive else 0
    others_max = max(
        (counts.get(a.slug, 0) for a in roster if a.archetype != "aggressive"),
        default=0,
    )
    agg_streak = _recent_non_aggressive_streak(roster, transcript)

    def weight(agent: "Agent") -> float:
        w = 1.0
        # Prefer agents who haven't hogged the mic.
        spoken = counts.get(agent.slug, 0)
        w += max(0, 3 - spoken) * 0.35

        # Early brawl — everyone must speak before turn 4 (Rita-vanishes fix).
        if turn_count <= 2 and spoken == 0:
            w += 5.0
        elif turn_count <= 3 and spoken == 0:
            w += 3.0

        # Fair share — stop one archetype from vanishing (Andy problem).
        fair = max(1, turn_count // max(1, len(roster)))
        if spoken < fair - 1:
            w += (fair - spoken) * 0.9
        if agent.archetype == "aggressive":
            if agg_spoken < others_max - 1:
                w += 2.8
            if turn_count >= 3 and agg_spoken <= 1:
                w += 2.2
            if agg_streak >= 3:
                w += 1.8 + min(2.0, agg_streak * 0.35)

        if interrupting:
            if agent.archetype == "aggressive":
                w += 1.8
            if agent.archetype == "dumb":
                w += 0.9
            if last_slug and stances.get(agent.slug) and stances.get(last_slug):
                if stances[agent.slug] != stances[last_slug]:
                    w += 1.4
                if stances[agent.slug] == "MAYBE":
                    w += 0.5
        else:
            # Normal reply: favor reasonable responding to dumb, etc.
            if last_slug:
                last_arch = next((a.archetype for a in roster if a.slug == last_slug), "")
                if last_arch == "dumb" and agent.archetype == "reasonable":
                    w += 1.6
                if last_arch == "reasonable" and agent.archetype == "aggressive":
                    w += 1.2
                if last_arch == "aggressive" and agent.archetype == "dumb":
                    w += 0.8
            # After bartender/audience, pull someone who'll react to the chaos.
            if last and last.get("is_system"):
                w += 0.6
                if agent.archetype == "aggressive":
                    w += 0.8

        # Audience heckle just landed — someone should address it.
        if state.get("last_audience_comment"):
            if agent.archetype in ("aggressive", "dumb"):
                w += 1.0

        return max(0.1, w)

    weights = [weight(a) for a in candidates]
    return random.choices(candidates, weights=weights, k=1)[0]


def build_chat_messages(agent: "Agent", transcript: list, system: str,
                        user_prompt: str) -> list[dict]:
    """Compress recent transcript into Ollama multi-turn messages.

    Alternating roles help the model continue a thread instead of restarting
    each turn from a flat text block.
    """
    messages: list[dict] = []
    if system:
        messages.append({"role": "system", "content": system})

    recent = [t for t in (transcript or []) if t.get("dialogue")][-HISTORY_WINDOW:]
    for t in recent:
        name = t.get("display_name", "Someone")
        from bar.services.schema import sanitize_dialogue
        line = sanitize_dialogue(t.get("dialogue", "").strip())
        if not line or line == "...hic...":
            continue
        if t.get("speaker_id") == agent.speaker_id:
            messages.append({"role": "assistant", "content": line})
        else:
            messages.append({"role": "user",
                             "content": f"{name}: {line}"})

    messages.append({"role": "user", "content": user_prompt})
    return messages


def tool_query(topic: str, transcript: list, state: dict) -> str:
    """Build a search query from the live thread, not just the last line."""
    bits = [topic]
    for t in (transcript or [])[-4:]:
        if not t.get("is_system") and t.get("dialogue"):
            bits.append(t["dialogue"][:100])
    raw = " ".join(bits)
    # Strip filler words for cleaner search.
    raw = re.sub(r"\b(oh|um|like|yeah|no|wait|hold on|bullshit)\b", " ", raw,
                 flags=re.IGNORECASE)
    return re.sub(r"\s{2,}", " ", raw).strip()[:200] or topic
