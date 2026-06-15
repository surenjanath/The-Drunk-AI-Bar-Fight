"""Generate turns — 100% from the local LLM (Ollama), grounded by tools."""

from __future__ import annotations

import logging
import re

from bar.agents import bartender, conversation, ollama_client, tools
from bar.agents.personas import (BARTENDER, build_bartender_prompt,
                                  build_turn_prompt, roster_names)
from bar.services import schema

logger = logging.getLogger(__name__)

_MAX_TOKENS = 280

_ARCHETYPE_TEMP = {
    "aggressive": 0.88,
    "reasonable": 0.72,
    "dumb": 0.86,
    "custom": 0.82,
}

_RETRY_SUFFIX = (
    "\n\nWRONG FORMAT. Reply with ONLY these 3 lines:\n"
    "SAY: <spoken words only>\n"
    "DO: idle\n"
    "DRUNK: 5\n"
    "No JSON. No extra fields. No metadata after SAY."
)

_VERDICT_RETRY_SUFFIX = (
    "\n\nWRONG VERDICT. Reply with ONLY these 4 lines:\n"
    "SAY: Last call — <exact winner name> wins this shitshow.\n"
    "DO: table_slam\n"
    "WINNER: <exact name from list>\n"
    "DRUNK: 0\n"
    "SAY must be a full sentence (25+ chars) naming the winner."
)


_RETRY_VARIETY = (
    "\n\nTOO REPETITIVE. Do NOT repeat the other person's words back as a "
    "question, and do NOT reuse your own opening words. Make a fresh point in "
    "your own words. Don't tag their name at the end."
)

_RETRY_TOPIC = (
    "\n\nYOU MUST STATE THE TOPIC OUT LOUD in your opening line — say what "
    "tonight's fight is about using words from the topic, THEN your position."
)

_RETRY_PHANTOM = (
    "\n\nNOBODY HAS SPOKEN YET. Do NOT name Andy, Rita, or Dave. "
    "State the topic and YOUR position only — no fake replies."
)

_RETRY_STANCE = (
    "\n\nWRONG SIDE. You just argued against YOUR assigned position. "
    "Stay on YOUR side of tonight's fight — do not flip."
)

_RETRY_LOOP = (
    "\n\nKEYWORD LOOP. You've beaten the same words to death. "
    "Drop loyalty/kibble/warmth metaphors — NEW angle: personal story, "
    "absurd example, or a different reason. Stay on topic."
)

_BARTENDER_RETRY = (
    "\n\nWRONG VOICE. You sound like an announcer. Talk like a tired bartender "
    "behind the counter — swear, groan, wonder what the fuck they're on about. "
    "No sports-commentator crap. SAY/DO format only."
)

_BARTENDER_VARIETY = (
    "\n\nTOO REPETITIVE. You already said something like that. React to the "
    "SPECIFIC new thing they just argued — new angle, new detail, not another "
    "'shut up' or 'jesus christ' line."
)

_BARTENDER_DISMISS = (
    "\n\nTOO GENERIC. No 'that's enough' or 'shut it' without content. "
    "React to WHAT they said — name the topic or the dumb point they made. "
    "Do NOT quote their words in quotation marks."
)


def _verdict_issues(parsed: dict, participants: list[str] | None) -> list[str]:
    issues = []
    dialogue = (parsed.get("dialogue") or "").strip()
    winner = parsed.get("winner")
    if not dialogue or dialogue == "...hic...":
        issues.append("short")
    elif len(dialogue) < 25 and not winner:
        issues.append("short")
    if len(dialogue) > 200:
        issues.append("verdict_too_long")
    if winner and participants and winner not in participants:
        issues.append("bad_winner")
    if dialogue and schema._NOBODY_WON.search(dialogue):
        if winner:
            issues.append("verdict_contradiction")
    elif participants and dialogue and winner:
        wlast = winner.split()[-1].lower()
        if wlast in dialogue.lower():
            if not re.search(
                    rf"\b{re.escape(wlast)}\b.*\b(?:wins?|won)\b",
                    dialogue, re.IGNORECASE):
                issues.append("verdict_contradiction")
        if re.search(rf"\b{re.escape(wlast)}\b.*\blost\b", dialogue.lower()):
            issues.append("verdict_mismatch")
    elif participants and dialogue:
        named = any(p.lower() in dialogue.lower() for p in participants)
        if not named and "nobody" not in dialogue.lower() and "no one" not in dialogue.lower():
            if not winner:
                issues.append("no_name")
    return issues


def _generate_with_retries(agent, messages, user_prompt, *, temp, names,
                           opening, topic_anchor, turn_count=0,
                           greg_recent=0, transcript=None, max_attempts=3,
                           stance=""):
    parsed = None
    for attempt in range(max_attempts):
        raw = ollama_client.chat(
            messages, temperature=max(0.5, temp - attempt * 0.1),
            max_tokens=_MAX_TOKENS, json_mode=False)
        parsed = schema.parse_turn(raw)
        parsed["dialogue"] = schema.sanitize_dialogue(parsed["dialogue"])
        issues = schema.dialogue_quality_issues(
            parsed["dialogue"], names, opening=opening,
            topic_anchor=topic_anchor, turn_count=turn_count,
            greg_recent=greg_recent, archetype=agent.archetype,
            transcript=transcript, agent_slug=agent.slug,
            stance=stance)
        if not issues:
            return parsed
        logger.info("Retry %s #%d (%s)", agent.display_name, attempt + 1, issues)
        suffix = _RETRY_SUFFIX
        if "no_topic_stated" in issues:
            suffix += _RETRY_TOPIC
        if "phantom_reply" in issues:
            suffix += _RETRY_PHANTOM
        if "stance_flip" in issues:
            suffix += _RETRY_STANCE
        if "keyword_loop" in issues:
            suffix += _RETRY_LOOP
        if any(i in issues for i in
               ("repeat_opener", "repeat_template", "parrot_opener")):
            suffix += _RETRY_VARIETY
        messages = messages + [
            {"role": "assistant", "content": raw},
            {"role": "user", "content": user_prompt + suffix},
        ]
    if parsed:
        parsed["dialogue"] = schema.sanitize_dialogue(parsed["dialogue"])
    return parsed


def generate_turn(agent, topic, transcript, *, current_slur,
                  interrupting=False, state=None, roster=None, tension=0):
    state = state or {}
    roster = roster or []
    names = roster_names(roster)
    anchor = state.get("topic_anchor") or topic

    context = ""
    if agent.tool_list:
        query = conversation.tool_query(topic, transcript, state)
        context = tools.run_tools(agent.tool_list, query)

    system = (
        agent.persona_prompt
        + "\n\nYou MUST use the SAY/DO/DRUNK line format. Never output JSON."
    )
    if context:
        system += "\n\nFacts (weave in, don't cite source):\n" + context

    reply_ctx = conversation.build_reply_context(
        agent, state, transcript, interrupting=interrupting, roster=roster)
    roster_lines = conversation.roster_stance_lines(roster, state)
    opening = reply_ctx.get("opening", not transcript)

    greg_recent = conversation.count_recent_greg(transcript)

    user_prompt = build_turn_prompt(
        topic, transcript, current_slur, interrupting,
        stance=state.get("stances", {}).get(agent.slug),
        your_name=agent.display_name,
        reply_context=reply_ctx,
        roster_lines=roster_lines,
    )

    messages = conversation.build_chat_messages(
        agent, transcript, system, user_prompt)

    temp = _ARCHETYPE_TEMP.get(agent.archetype, 0.85)
    if interrupting:
        temp = min(0.95, temp + 0.03)

    agent_stance = state.get("stances", {}).get(agent.slug, "")

    parsed = _generate_with_retries(
        agent, messages, user_prompt, temp=temp, names=names,
        opening=opening, topic_anchor=anchor,
        turn_count=state.get("turn_count", 0), greg_recent=greg_recent,
        transcript=transcript, stance=agent_stance)
    if not parsed:
        parsed = {"dialogue": "Hold on— let me finish this point.", "physical_action": "stumble",
                    "slur_level": current_slur}
    parsed["dialogue"] = schema.sanitize_dialogue(parsed["dialogue"])
    if parsed["slur_level"] is None:
        parsed["slur_level"] = current_slur
    return parsed


def generate_bartender(topic, transcript, *, verdict=False, participants=None,
                       stats=None, redirect=False, stray_words="",
                       addressed=False, question=""):
    prompt = build_bartender_prompt(
        topic, transcript, verdict=verdict, participants=participants,
        stats=stats, redirect=redirect, stray_words=stray_words,
        addressed=addressed, question=question)
    system = (
        BARTENDER["persona_prompt"]
        + "\n\nUse SAY/DO line format only. Never output JSON."
    )
    if verdict:
        return _generate_verdict(
            prompt, system, participants=participants, stats=stats or {})

    parsed = None
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": prompt},
    ]
    for attempt in range(3):
        raw = ollama_client.chat(
            messages, temperature=max(0.65, 0.82 - attempt * 0.06),
            max_tokens=160, json_mode=False)
        parsed = schema.parse_turn(raw)
        parsed["dialogue"] = schema.sanitize_dialogue(parsed["dialogue"])
        parsed["slur_level"] = 0
        parsed["dialogue"] = schema.sanitize_bartender_line(
            parsed["dialogue"], transcript)
        issues = schema.bartender_quality_issues(parsed["dialogue"], transcript)
        if not issues:
            return parsed
        logger.info("Bartender retry #%d (%s)", attempt + 1, issues)
        retry = _BARTENDER_RETRY
        if "bartender_repeat" in issues:
            retry += _BARTENDER_VARIETY
        if any(i in issues for i in ("generic_dismiss", "generic_filler")):
            retry += _BARTENDER_DISMISS
        if "bartender_quote" in issues:
            retry += _BARTENDER_DISMISS
        messages = messages + [
            {"role": "assistant", "content": raw},
            {"role": "user", "content": prompt + retry},
        ]
    return parsed


def _generate_verdict(prompt, system, *, participants, stats, max_attempts=3):
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": prompt},
    ]
    parsed = None
    for attempt in range(max_attempts):
        raw = ollama_client.chat(
            messages, temperature=max(0.45, 0.65 - attempt * 0.08),
            max_tokens=220, json_mode=False)
        parsed = schema.parse_turn(raw)
        parsed["dialogue"] = schema.sanitize_verdict_dialogue(parsed["dialogue"])
        parsed["winner"] = schema.extract_winner(raw, participants)
        parsed = schema.reconcile_verdict(parsed)
        parsed["slur_level"] = 0
        if parsed["physical_action"] == "idle":
            parsed["physical_action"] = "table_slam"
        issues = _verdict_issues(parsed, participants)
        if not issues:
            return parsed
        if parsed.get("winner") in (participants or []) and issues == ["short"]:
            parsed["dialogue"] = (
                f"Last call — {parsed['winner']} wins. Christ. Everybody out."
            )
            return parsed
        logger.info("Verdict retry #%d (%s)", attempt + 1, issues)
        messages = messages + [
            {"role": "assistant", "content": raw},
            {"role": "user", "content": prompt + _VERDICT_RETRY_SUFFIX},
        ]

    fallback = bartender.build_verdict_fallback(participants, stats)
    if parsed:
        parsed = schema.reconcile_verdict(parsed)
    if parsed and parsed.get("winner") in (participants or []):
        # Keep LLM winner if dialogue failed but WINNER line parsed.
        fallback["winner"] = parsed["winner"]
        if parsed["winner"]:
            fallback["dialogue"] = (
                f"Last call — {parsed['winner']} wins. Christ. Everybody out."
            )
    logger.warning("Verdict fell back to template: %s", fallback.get("dialogue"))
    return fallback
