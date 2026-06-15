"""Text-to-speech pipeline using Edge-TTS.

Synthesises a line to an audio file in MEDIA_ROOT/tts/ and returns its media
URL. Numbers are normalised to words first; each voice's rate is sped up by a
global TTS_RATE_BOOST. Optional: returns "" (silent) if disabled/unavailable.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
from pathlib import Path

from django.conf import settings

from bar.services.config import runtime_config
from bar.services.speech_text import normalize_for_speech

logger = logging.getLogger(__name__)

_TTS_DIR = Path(settings.MEDIA_ROOT) / "tts"


def _pct(s: str) -> int:
    m = re.search(r"[+-]?\d+", str(s or ""))
    return int(m.group(0)) if m else 0


def _combine_rate(base: str, boost: str) -> str:
    total = _pct(base) + _pct(boost)
    return f"+{total}%" if total >= 0 else f"{total}%"


def synthesize(text: str, *, voice: str, rate: str = "+0%",
               pitch: str = "+0Hz") -> str:
    """Return a media URL for spoken ``text``, or "" if unavailable."""
    cfg = runtime_config()
    if not cfg.tts_enabled or cfg.tts_engine != "edge" or not text.strip():
        return ""

    spoken = normalize_for_speech(text)
    rate = _combine_rate(rate, getattr(settings, "TTS_RATE_BOOST", "+0%"))
    digest = hashlib.sha1(
        f"{voice}|{rate}|{pitch}|{spoken}".encode("utf-8")
    ).hexdigest()[:16]
    out_path = _TTS_DIR / f"{digest}.mp3"
    rel_url = f"{settings.MEDIA_URL}tts/{digest}.mp3"

    if out_path.exists():
        return rel_url

    try:
        import edge_tts  # noqa: WPS433 (optional dependency)
    except ImportError:
        logger.info("edge-tts not installed; skipping audio.")
        return ""

    _TTS_DIR.mkdir(parents=True, exist_ok=True)

    async def _run():
        communicate = edge_tts.Communicate(
            spoken, voice=voice, rate=rate, pitch=pitch
        )
        await communicate.save(str(out_path))

    try:
        asyncio.run(_run())
    except Exception as exc:  # pragma: no cover - network/voice failures
        logger.warning("Edge-TTS failed (%s); continuing silently.", exc)
        if out_path.exists():
            out_path.unlink(missing_ok=True)
        return ""

    return rel_url if out_path.exists() else ""
