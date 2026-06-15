"""Strict turn-output parsing — line format primary, JSON fallback.

Local models (llama3.2) often corrupt JSON by appending fake metadata
(heat, profanity, actions) inside the dialogue string. Line format fixes that.
"""

from __future__ import annotations

import json
import re
import unicodedata

from bar.models import PHYSICAL_ACTIONS

_ACTION_SET = set(PHYSICAL_ACTIONS)

_JSON_OBJ = re.compile(r"\{.*\}", re.DOTALL)
_DIALOGUE_RE = re.compile(
    r'"dialogue"\s*:\s*"((?:[^"\\]|\\.)*)"',
    re.DOTALL | re.IGNORECASE,
)
_ACTION_RE = re.compile(
    r'"physical_action"\s*:\s*"([a-z_]+)"', re.IGNORECASE)
_SLUR_RE = re.compile(r'"slur_level"\s*:\s*(\d+)', re.IGNORECASE)

_LINE_SAY = re.compile(r"^SAY:\s*(.+)$", re.MULTILINE | re.IGNORECASE)
_LINE_DO = re.compile(r"^DO:\s*([a-z_]+)\s*$", re.MULTILINE | re.IGNORECASE)
_LINE_DRUNK = re.compile(r"^DRUNK:\s*(\d+)\s*$", re.MULTILINE | re.IGNORECASE)
_LINE_WINNER = re.compile(r"^WINNER:\s*(.+)$", re.MULTILINE | re.IGNORECASE)

# Cut dialogue at the first sign of leaked metadata / fake JSON tail.
_LEAK_CUTOFF = re.compile(
    r"""
    ['"]\s*:\s*['"]?                                  # ':'
    |['"]\s*,\s*['"]?\s*:\s*                         # ',':'
    |\b(?:physical_action|slur_level|profanity|heat|phase|
       topic|beat|extreme_drunk|aggressive_andy)\b
    |['"]\s*(?:"""
    + "|".join(re.escape(a) for a in PHYSICAL_ACTIONS)
    + r""")\b
    |\d+/10\s*['"]
    """,
    re.IGNORECASE | re.VERBOSE,
)

_META_TAIL = re.compile(
    r"['\"]?\s*:\s*['\"]?\d+.*$|"
    r"['\"]?\s*:\s*['\"]?(?:"
    + "|".join(re.escape(a) for a in PHYSICAL_ACTIONS)
    + r")['\"]?\s*.*$",
    re.IGNORECASE,
)

_CANNED_OPENERS = re.compile(
    r"^\s*(?:what the fuck|what the hell|are you fucking kidding)",
    re.IGNORECASE,
)
_BANNED = re.compile(
    r"\b(conspiracy_db|web_search|wikipedia|duckduckgo|"
    r"physical_action|slur_level|speaker_id|display_name)\b",
    re.IGNORECASE,
)
_ROSTER_PREFIX = re.compile(
    r"^(?:Aggressive Andy|Reasonable Rita|Dumb Dave|The Bartender)\s*:\s*",
    re.IGNORECASE,
)


def parse_turn(raw: str) -> dict:
    """Parse LLM output into a safe turn dict."""
    line = _parse_line_format(raw)
    if line:
        return line
    return _parse_json_format(raw)


def _parse_line_format(raw: str) -> dict | None:
    text = _strip_fences(raw or "").strip()
    m_say = _LINE_SAY.search(text)
    if not m_say:
        return None
    dialogue = sanitize_dialogue(m_say.group(1).strip())
    action = "idle"
    m_do = _LINE_DO.search(text)
    if m_do and m_do.group(1).lower() in _ACTION_SET:
        action = m_do.group(1).lower()
    slur = None
    m_drunk = _LINE_DRUNK.search(text)
    if m_drunk:
        slur = _clamp(int(m_drunk.group(1)))
    return {
        "dialogue": dialogue,
        "physical_action": action,
        "slur_level": slur,
    }


def _parse_json_format(raw: str) -> dict:
    dialogue, action, slur = "", "idle", None
    text = _strip_fences(raw or "").strip()
    data = _extract_json(text)
    if data:
        dialogue = str(data.get("dialogue", "")).strip()
        action = str(data.get("physical_action", "idle")).strip().lower()
        try:
            slur = int(data.get("slur_level"))
        except (TypeError, ValueError):
            slur = None
    if not dialogue:
        dialogue = _extract_dialogue_regex(text)
    if not dialogue:
        # Salvage: treat entire response as speech, cut leaks in sanitize.
        dialogue = text
    if action not in _ACTION_SET:
        m = _ACTION_RE.search(text)
        action = m.group(1).lower() if m and m.group(1).lower() in _ACTION_SET else "idle"
    if slur is None:
        m = _SLUR_RE.search(text)
        if m:
            slur = int(m.group(1))
    return {
        "dialogue": sanitize_dialogue(dialogue),
        "physical_action": action,
        "slur_level": _clamp(slur) if slur is not None else None,
    }


def sanitize_dialogue(text: str) -> str:
    """Strip leaks — only keep speakable bar dialogue."""
    return _sanitize_spoken(text, min_len=12, hic_fallback=True)


def sanitize_verdict_dialogue(text: str) -> str:
    """Verdict lines must never collapse to a drunk hic placeholder."""
    return _sanitize_spoken(text, min_len=20, hic_fallback=False)


def _sanitize_spoken(text: str, *, min_len: int, hic_fallback: bool) -> str:
    text = _normalize_unicode(text or "")
    text = _ROSTER_PREFIX.sub("", text.strip())
    text = _cut_at_leak(text)
    text = _META_TAIL.sub("", text)
    text = _BANNED.sub("", text)
    text = text.replace("{", "").replace("}", "")
    text = text.replace("*", "")
    text = re.sub(r"[\u2018\u2019\u201c\u201d]+", "'", text)
    # Remove orphaned quote-colon-action fragments anywhere.
    for act in PHYSICAL_ACTIONS:
        text = re.sub(rf"['\"]?\s*:\s*['\"]?{re.escape(act)}['\"]?", "", text,
                      flags=re.IGNORECASE)
    text = re.sub(r"['\"]?\s*:\s*['\"]?\d+", "", text)
    text = re.sub(r"\s+DO\s*$", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s+WINNER:.*$", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s+DRUNK:.*$", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s+SAY:.*$", "", text, flags=re.IGNORECASE)
    # Strip leaked action labels spoken aloud (e.g. "Table slam." at end).
    for act in PHYSICAL_ACTIONS:
        spaced = act.replace("_", " ")
        text = re.sub(
            rf"[.,\s]*\b{re.escape(spaced)}\b\.?", "", text, flags=re.IGNORECASE)
        text = re.sub(
            rf"[.,\s]*\b{re.escape(act)}\b\.?", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s{2,}", " ", text).strip(" ,;:-—'\"`").strip()
    if len(text) < min_len:
        return "...hic..." if hic_fallback else ""
    return text[:600]


def sanitize_bartender_line(dialogue: str, transcript: list) -> str:
    dialogue = sanitize_dialogue(dialogue)
    last = None
    for t in reversed(transcript or []):
        if not t.get("is_system") and t.get("dialogue"):
            last = t["dialogue"]
            break
    if last and _is_echo(dialogue, last):
        return "Christ, I can't follow any of this shit."
    return dialogue


_ANNOUNCER_BANS = re.compile(
    r"takes this one|waste of oxygen|another one bites|ladies and gentlemen|"
    r"without further ado|and the winner is|that'?s all folks|step right up|"
    r"in tonight'?s|coming up next|spectacular waste|this just in|"
    r"folks at home|round of applause",
    re.IGNORECASE,
)

_BARTENDER_GENERIC = re.compile(
    r"^(?:alright|okay|ok)[,.]?\s*that'?s enough\.?$|"
    r"^for christ'?s sake[,.]?\s*shut\s+it\.?$|"
    r"^shut\s+(?:the\s+fuck\s+)?up[,.]?\s*(?:you\s+two|you\s+lot)?\.?$|"
    r"^that'?s enough\.?$|^settle\s+down\.?$|^keep\s+it\s+down\.?$",
    re.IGNORECASE,
)

_BARTENDER_QUOTE = re.compile(r"['\"][^'\"]{6,}['\"]")


def bartender_quality_issues(dialogue: str, transcript: list | None) -> list[str]:
    """Reject announcer-speak and generic referee filler."""
    issues = []
    if not dialogue or dialogue == "...hic...":
        issues.append("empty")
        return issues
    if len(dialogue) < 12:
        issues.append("too_short")
    if _has_leak_markers(dialogue):
        issues.append("json_leak")
    if _ANNOUNCER_BANS.search(dialogue):
        issues.append("announcer_voice")
    if _BARTENDER_GENERIC.match(dialogue.strip()):
        issues.append("generic_dismiss")
    if _BARTENDER_QUOTE.search(dialogue):
        issues.append("bartender_quote")
    low = dialogue.lower()
    generic = (
        "get a hobby", "settle down", "take it outside", "cool it",
        "another round", "keep it down", "that's enough", "shut it",
        "shut the fuck up", "alright, that's enough",
    )
    if any(g in low for g in generic):
        recent = [
            t for t in (transcript or [])[-3:]
            if t.get("speaker_id") == "agent_bartender" and t.get("dialogue")
        ]
        if any(g in (t.get("dialogue") or "").lower() for t in recent for g in generic):
            issues.append("generic_filler")
    if _bartender_repeats(dialogue, transcript):
        issues.append("bartender_repeat")
    return issues


def _bartender_repeats(dialogue: str, transcript: list | None) -> bool:
    """True when this bartender line is too similar to a recent bartender line."""
    recent = [
        t.get("dialogue", "") for t in (transcript or [])
        if t.get("speaker_id") == "agent_bartender" and t.get("dialogue")
    ][-2:]
    if not recent:
        return False
    low = dialogue.lower()
    dismiss = {"shut", "jesus", "christ", "quiet", "settle", "enough", "down", "fuck"}
    cur = set(re.findall(r"[a-z]+", low))
    for prev in recent:
        prev_low = prev.lower()
        prev_words = set(re.findall(r"[a-z]+", prev_low))
        # Short dismissive lines repeating the same vibe (Brawl #23 pattern).
        if len(low) < 60 and len(prev_low) < 60:
            if len((cur & dismiss) & (prev_words & dismiss)) >= 1:
                return True
        cur_long = {w for w in re.findall(r"[a-z]{4,}", low)}
        prev_long = {w for w in re.findall(r"[a-z]{4,}", prev_low)}
        noise = {
            "jesus", "christ", "shut", "fuck", "hell", "damn", "your", "that",
            "this", "with", "have", "been", "what", "they", "them", "just",
            "idiots", "guys", "down", "stop", "enough",
        }
        overlap = {w for w in (cur_long & prev_long) if w not in noise}
        if len(overlap) >= 2:
            return True
    return False


def dialogue_quality_issues(dialogue: str, roster_names: list[str] | None,
                            *, opening: bool = False,
                            topic_anchor: str = "",
                            turn_count: int = 0,
                            greg_recent: int = 0,
                            archetype: str = "",
                            transcript: list | None = None,
                            agent_slug: str = "",
                            stance: str = "") -> list[str]:
    issues = []
    if not dialogue or dialogue == "...hic...":
        issues.append("empty")
        return issues
    low = dialogue.lower()
    if len(dialogue) < 20:
        issues.append("too_short")
    if _has_leak_markers(dialogue):
        issues.append("json_leak")
    if opening and _CANNED_OPENERS.search(dialogue):
        issues.append("canned_opener")
    if opening and topic_anchor:
        keys = [k for k in topic_keywords(topic_anchor) if len(k) >= 4]
        if keys and not any(k in low for k in keys):
            issues.append("no_topic_stated")
    barfly_spoken = any(
        not t.get("is_system") for t in (transcript or [])
    )
    if opening and not barfly_spoken and roster_names:
        for n in roster_names:
            if "bartender" in (n or "").lower():
                continue
            nlow = n.lower()
            parts = [p for p in nlow.split() if len(p) >= 3]
            if nlow in low or any(
                re.search(rf"\b{re.escape(p)}\b", low) for p in parts
            ):
                issues.append("phantom_reply")
                break
    if "greg" in low and greg_recent >= 2:
        issues.append("greg_spiral")
    if "greg" in low and archetype != "dumb" and greg_recent >= 1:
        issues.append("greg_hijack")
    if topic_anchor and not opening and turn_count >= 1:
        keys = topic_keywords(topic_anchor)
        if keys and not any(k in low for k in keys):
            issues.append("off_topic")
    issues.extend(repetition_issues(
        dialogue, transcript, agent_slug=agent_slug,
        topic_anchor=topic_anchor))
    issues.extend(stance_issues(dialogue, stance, topic_anchor))
    loop_hit, _ = detect_keyword_loop(transcript, dialogue, topic_anchor)
    if loop_hit:
        issues.append("keyword_loop")
    return issues


_YOURE_TEMPLATE = re.compile(
    r"you'?re\s+\w+,?\s*(?:andy|rita|dave|aggressive|reasonable|dumb)",
    re.IGNORECASE,
)

# Common words that don't count as a meaningful "echo" of the previous line.
_ECHO_NOISE = {
    "the", "a", "an", "you", "your", "yeah", "oh", "so", "and", "but",
    "is", "it", "that", "this", "what", "like", "just", "now", "well",
    "goddamn", "fucking", "fuck", "shit", "damn", "bastard", "hell",
    "jesus", "christ", "prick", "idiot", "stupid", "dumb",
    "andy", "rita", "dave",
}


def _echoes_previous(dialogue: str, prev_dialogue: str,
                     topic_keys: list[str]) -> bool:
    """True when the line opens by parroting the previous speaker's words
    (e.g. 'Composing a poem?' / 'A nebula?' / 'Drowning in logic?')."""
    if not prev_dialogue:
        return False
    prev_low = prev_dialogue.lower()
    cur = re.findall(r"[a-z']+", dialogue.lower())[:5]
    if not cur:
        return False

    def meaningful(w):
        return (len(w) >= 5 and w not in _ECHO_NOISE
                and not any(w.startswith(k) or k.startswith(w) for k in topic_keys))

    # Leading 2-3 word phrase repeated verbatim from the previous line.
    for n in (3, 2):
        if len(cur) >= n:
            phrase = " ".join(cur[:n])
            if phrase in prev_low and any(meaningful(w) for w in cur[:n]):
                return True
    # A distinctive opening word lifted straight from the previous line
    # (e.g. 'You are COMPOSING a poem?', 'A NEBULA?').
    for w in cur[:4]:
        if meaningful(w) and re.search(rf"\b{re.escape(w)}\b", prev_low):
            return True
    return False


def _question_opener_echo(dialogue: str, prev_dialogue: str) -> bool:
    """Catch 'Trust a cat?' / 'Warmth?' echoing the prior line's question."""
    if not prev_dialogue:
        return False
    text = (dialogue or "").strip()
    prev_low = prev_dialogue.lower()
    m = re.match(r"^[\"']?([^.!]{2,60})\?", text)
    if not m:
        return False
    chunk = m.group(1).lower().strip()
    if not chunk:
        return False
    if chunk in prev_low:
        return True
    words = chunk.split()
    if len(words) >= 2:
        if " ".join(words[:2]) in prev_low or " ".join(words[-2:]) in prev_low:
            return True
    if len(words) == 1 and len(words[0]) >= 4 and words[0] in prev_low:
        return True
    return False


_LOOP_STOP = {
    "would", "could", "should", "about", "their", "there", "these", "those",
    "really", "actually", "still", "insist", "based", "what", "when", "with",
    "that", "this", "your", "you", "they", "them", "have", "been", "from",
    "just", "like", "some", "more", "very", "much", "also", "then", "than",
    "into", "over", "only", "even", "well", "because", "think", "goddamn",
    "fucking", "absolute", "utterly", "kind", "kinda", "sort", "pretty",
}


def _keywords_non_topic(line: str, topic_anchor: str) -> set[str]:
    """Content words in a line minus topic vocabulary."""
    words = re.findall(r"[a-z]{4,}", (line or "").lower())
    topic_k: set[str] = set(topic_keywords(topic_anchor))
    for k in list(topic_k):
        if len(k) > 5:
            topic_k.add(k[:5])
    return {
        w for w in words
        if w not in topic_k and w not in _LOOP_STOP
        and not any(w.startswith(t) or t.startswith(w) for t in topic_k)
    }


def detect_keyword_loop(transcript: list | None, dialogue: str,
                        topic_anchor: str) -> tuple[bool, str]:
    """True when this line continues a non-topic keyword loop."""
    agent_lines = [
        t for t in (transcript or [])
        if not t.get("is_system") and (t.get("dialogue") or "").strip()
    ]
    if len(agent_lines) < 2:
        return False, ""
    new_k = _keywords_non_topic(dialogue, topic_anchor)
    if len(new_k) < 2:
        return False, ""
    if agent_lines:
        last_overlap = new_k & _keywords_non_topic(
            agent_lines[-1]["dialogue"], topic_anchor)
        if len(last_overlap) >= 3:
            return True, ", ".join(sorted(last_overlap)[:4])
    shared_all: set[str] = set()
    hits = 0
    for t in agent_lines[-2:]:
        overlap = new_k & _keywords_non_topic(t["dialogue"], topic_anchor)
        if len(overlap) >= 2:
            hits += 1
            shared_all |= overlap
    if hits >= 2:
        return True, ", ".join(sorted(shared_all)[:4])
    previews = [t["dialogue"] for t in agent_lines[-2:]] + [dialogue]
    if len(previews) == 3:
        k0, k1, k2 = (
            _keywords_non_topic(previews[0], topic_anchor),
            _keywords_non_topic(previews[1], topic_anchor),
            _keywords_non_topic(previews[2], topic_anchor),
        )
        triple = k0 & k1 & k2
        if len(triple) >= 2:
            return True, ", ".join(sorted(triple)[:4])
    return False, ""


def repetition_issues(dialogue: str, transcript: list | None,
                      *, agent_slug: str = "",
                      topic_anchor: str = "") -> list[str]:
    """Flag recycled openers, parroting, and over-used insult templates."""
    issues = []
    if not dialogue:
        return issues
    words = dialogue.lower().split()
    opener = " ".join(words[:3]) if len(words) >= 3 else dialogue.lower()

    own_prev = None
    other_prev = None
    for t in reversed(transcript or []):
        if t.get("is_system") or not t.get("dialogue"):
            continue
        is_self = agent_slug and agent_slug in (t.get("speaker_id") or "")
        if is_self and own_prev is None:
            own_prev = t["dialogue"]
        if not is_self and other_prev is None:
            other_prev = t["dialogue"]
        if own_prev is not None and other_prev is not None:
            break

    if own_prev:
        prev_words = own_prev.lower().split()
        prev_opener = " ".join(prev_words[:3]) if len(prev_words) >= 3 else ""
        if opener and prev_opener and opener == prev_opener:
            issues.append("repeat_opener")

    if _echoes_previous(dialogue, other_prev or "",
                        topic_keywords(topic_anchor)):
        issues.append("parrot_opener")
    elif other_prev and _question_opener_echo(dialogue, other_prev):
        issues.append("parrot_opener")

    if _YOURE_TEMPLATE.search(dialogue):
        recent = [
            t for t in (transcript or [])[-4:]
            if not t.get("is_system") and t.get("dialogue")
        ]
        if sum(1 for t in recent if _YOURE_TEMPLATE.search(t["dialogue"])) >= 1:
            issues.append("repeat_template")
    return issues


def topic_keywords(anchor: str) -> list[str]:
    """Derive checkable nouns/verbs from any fight topic."""
    stop = {
        "would", "could", "should", "about", "their", "there", "these",
        "those", "really", "actually", "still", "insist", "based",
        "moon", "the", "and", "you", "your", "that", "this", "with", "from",
        "they", "them", "operate", "prioritize", "does", "have", "been",
        "were", "being", "into", "than", "then", "when", "what", "which",
        "are", "was", "not", "can", "how", "why", "who", "our", "out",
        "one", "two", "all", "any", "for", "but", "its", "his", "her",
        "she", "him", "too", "also", "just", "like", "more", "most",
        "some", "very", "much", "many", "well", "even", "only", "over",
    }
    words = re.findall(r"[a-z]{3,}", (anchor or "").lower())
    keys: set[str] = set()
    for w in words:
        if w in stop:
            continue
        keys.add(w)
        if len(w) > 5:
            keys.add(w[:5])
    return list(keys)[:12]


def line_matches_topic(line: str, anchor: str) -> bool:
    keys = [k for k in topic_keywords(anchor) if len(k) >= 4]
    if not keys:
        return True
    low = (line or "").lower()
    return any(k in low for k in keys)


def extract_winner(raw: str, participants):
    text = raw or ""
    m = _LINE_WINNER.search(text)
    if m:
        want = m.group(1).strip().lower()
    else:
        data = _extract_json(text) or {}
        want = str(data.get("winner", "")).strip().lower()
    if not want or want in ("none", "nobody", "no one", "draw", "tie", ""):
        return None
    for name in participants or []:
        n = name.lower()
        if want == n or want in n or n.split()[0] in want or n in want:
            return name
    return None


def _has_leak_markers(text: str) -> bool:
    low = text.lower()
    if any(c in text for c in ('":"', "':", "':")):
        if _LEAK_CUTOFF.search(text):
            return True
    if any(tok in low for tok in (
        "physical_action", "slur_level", "profanity", "extreme_drunk",
        "aggressive_andy", "'beat'", "heat'",
    )):
        return True
    for act in PHYSICAL_ACTIONS:
        if re.search(rf"['\"]?\s*:\s*['\"]?{act}", text, re.I):
            return True
    return False


def _cut_at_leak(text: str) -> str:
    m = _LEAK_CUTOFF.search(text)
    if m and m.start() > 12:
        text = text[: m.start()]
    return text


def _is_echo(dialogue: str, source: str) -> bool:
    d, s = dialogue.lower().strip(), source.lower().strip()
    if len(s) < 24:
        return False
    return d == s or s in d or (s[:50] in d and len(d) < len(s) * 1.4)


def _extract_json(raw: str):
    match = _JSON_OBJ.search(raw or "")
    if not match:
        return None
    blob = match.group(0)
    try:
        return json.loads(blob)
    except (ValueError, TypeError):
        pass
    try:
        fixed = re.sub(r'""\s*:', '"dialogue":', blob, count=1)
        fixed = re.sub(r',\s*""\s*:\s*"([a-z_]+)"',
                       r', "physical_action": "\1"', fixed)
        fixed = re.sub(r',\s*""\s*:\s*(\d+)', r', "slur_level": \1', fixed)
        return json.loads(fixed)
    except (ValueError, TypeError):
        return None


def _extract_dialogue_regex(raw: str) -> str:
    m = _DIALOGUE_RE.search(raw or "")
    if not m:
        return ""
    return _cut_at_leak(m.group(1).replace('\\"', '"').replace("\\n", " "))


def _strip_fences(text: str) -> str:
    return re.sub(r"```[a-zA-Z]*", "", text or "").replace("```", "")


def _normalize_unicode(text: str) -> str:
    # Mojibake replacement char — use space between words, dash elsewhere.
    text = re.sub(r"(\w)\ufffd(\w)", r"\1 \2", text)
    text = text.replace("\ufffd", " ")
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("\u2014", "—").replace("\u2013", "-")
    text = text.replace("\u2018", "'").replace("\u2019", "'")
    text = text.replace("\u201c", '"').replace("\u201d", '"')
    # Collapse letter-glued dashes: "sphere—a" -> "sphere — a"
    text = re.sub(r"(\w)—(\w)", r"\1 — \2", text)
    text = re.sub(r"  +", " ", text)
    # Stray control/replacement bytes sometimes stored as lone symbols.
    text = text.replace("\x00", "").replace("\x7f", "")
    return text


_NOBODY_WON = re.compile(
    r"\bnobody won\b|\bno winner\b|\bno one won\b|\bnobody wins\b|\bjust a draw\b",
    re.IGNORECASE,
)


def reconcile_verdict(parsed: dict) -> dict:
    """Align winner field with what the spoken verdict actually says."""
    dialogue = (parsed.get("dialogue") or "").strip()
    dlow = dialogue.lower()
    if _NOBODY_WON.search(dlow):
        parsed["winner"] = None
    elif parsed.get("winner") and dialogue:
        wlast = parsed["winner"].split()[-1].lower()
        if wlast in dlow and not re.search(
                rf"\b{re.escape(wlast)}\b.*\b(?:wins?|won)\b", dlow):
            if _NOBODY_WON.search(dlow) or "cut" in dlow or "get out" in dlow:
                # Name mentioned but not as winner (e.g. "Dave, you're cut").
                if not re.search(rf"\b{re.escape(wlast)}\b.*\bwins?\b", dlow):
                    parsed["winner"] = None
    return parsed


def _topic_stance_markers(topic_anchor: str) -> tuple[list[str], list[str]]:
    """Return (markers_for_yes, markers_for_no) for the fight topic."""
    t = (topic_anchor or "").lower()
    if "flat" in t and "earth" in t:
        yes_m = [
            "earth is flat", "is flat", "not a sphere", "not round", "flat earth",
            "no curvature", "not some curve", "not curvature", "simple distance, not",
            "distance, not", "refuse to see", "isn't round", "isnt round",
            "not round", "no curve",
        ]
        no_m = [
            "sphere", "spheroid", "curved", "curvature", "round earth", "oblate",
            "not flat", "isn't flat", "isnt flat", "around a curve", "going around",
            "obviously not", "is a sphere", "it's a sphere",
        ]
        return yes_m, no_m
    if "simulation" in t or "simulat" in t:
        yes_m = [
            "living in a simulation", "in a simulation", "simulation is real",
            "we're simulated", "is a simulation", "simulated world",
        ]
        no_m = [
            "not a simulation", "isn't a simulation", "not simulated",
            "absolute bullshit", "digital horseshit", "is real", "real world",
        ]
        return yes_m, no_m
    if "wet" in t and "water" in t:
        yes_m = ["water is wet", "is wet", "obviously wet", "wet because", "soaking wet"]
        no_m = ["not wet", "isn't wet", "isnt wet", "water isn't", "wetness is just"]
        return yes_m, no_m
    if "trust" in t:
        yes_m = [
            "you can trust", "worth trusting", "trustworthy", "trust them",
            "earn your trust", "purr means", "means trust", "cats are loyal",
            "will trust", "deserve trust",
        ]
        no_m = [
            "can't trust", "cannot trust", "don't trust", "never trust",
            "bullshit", "untrustworthy", "not loyal", "self-serving",
            "unpredictable", "devoid of", "don't give a shit", "getting used",
            "delusional",
        ]
        return yes_m, no_m
    if t.endswith("?") or re.match(r"^(is|are|can|do|does|should|would|will) ", t):
        return _derive_stance_markers(topic_anchor)
    return [], []


def _derive_stance_markers(topic_anchor: str) -> tuple[list[str], list[str]]:
    """Auto-build YES/NO phrase markers from any question-style topic."""
    t = (topic_anchor or "").lower().strip().rstrip("?")
    nouns = [w for w in topic_keywords(topic_anchor) if len(w) >= 4][:5]
    yes_m = [
        "obviously yes", "hell yes", "absolutely", "of course",
        "is true", "it's true", "definitely", "you can",
    ]
    no_m = [
        "bullshit", "isn't", "aren't", "not true", "obviously not",
        "no way", "complete crap", "that's false", "is not", "don't buy",
        "delusional", "joke", "pathetic",
    ]
    for n in nouns:
        yes_m.extend([f"{n} is real", f"trust the {n}", f"{n} are real"])
        no_m.extend([f"{n} isn't", f"can't trust", f"{n} is bullshit"])
    if "trust" in t:
        yes_m.extend(["you can trust", "worth trusting", "trustworthy"])
        no_m.extend(["can't trust", "don't trust", "never trust", "not loyal"])
    return yes_m, no_m


def stance_issues(dialogue: str, stance: str, topic_anchor: str) -> list[str]:
    """Flag lines that argue the opposite of the fighter's assigned side."""
    if not dialogue or not stance or stance == "MAYBE":
        return []
    low = dialogue.lower()
    yes_m, no_m = _topic_stance_markers(topic_anchor)
    if yes_m or no_m:
        hit_yes = sum(1 for p in yes_m if p in low)
        hit_no = sum(1 for p in no_m if p in low)
        if stance == "YES" and hit_no >= 1 and hit_no >= hit_yes:
            return ["stance_flip"]
        if stance == "NO" and hit_yes >= 1 and hit_yes >= hit_no:
            return ["stance_flip"]
        return []
    # Generic fallback for yes/no question topics.
    if stance == "YES":
        deny = [
            "bullshit", "isn't true", "not true", "is not true", "obviously not",
            "that's false", "no way", "complete crap", "isn't a ", "aren't ",
            "is not a ", "not a ",
        ]
        if any(d in low for d in deny):
            return ["stance_flip"]
    elif stance == "NO":
        affirm = [
            "obviously true", "it's true", "it is true", "is absolutely",
            "definitely is", "of course it", "hell yes it's", "is real",
        ]
        if any(a in low for a in affirm):
            return ["stance_flip"]
    return []


def _topic_keywords(anchor: str) -> list[str]:
    return topic_keywords(anchor)


def _clamp(value: int) -> int:
    return max(0, min(10, int(value)))
