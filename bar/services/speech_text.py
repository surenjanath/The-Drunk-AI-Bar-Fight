"""Normalise text for TTS: numbers -> words, and trim pause-inducing marks.

Edge-TTS reads bare digit strings one digit at a time and inserts long pauses
for "...", em-dashes, and repeated "!!!". We clean those for the spoken text
only — the on-screen dialogue keeps its original punctuation/digits.
"""

from __future__ import annotations

import re

_ONES = ["zero", "one", "two", "three", "four", "five", "six", "seven",
         "eight", "nine", "ten", "eleven", "twelve", "thirteen", "fourteen",
         "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy",
         "eighty", "ninety"]
_SCALES = [(10 ** 9, "billion"), (10 ** 6, "million"), (1000, "thousand"),
           (100, "hundred")]


def _two(n: int) -> str:
    if n < 20:
        return _ONES[n]
    tens, ones = divmod(n, 10)
    return _TENS[tens] + ("-" + _ONES[ones] if ones else "")


def int_to_words(n: int) -> str:
    if n < 0:
        return "minus " + int_to_words(-n)
    if n < 100:
        return _two(n)
    for value, name in _SCALES:
        if n >= value:
            high, rest = divmod(n, value)
            words = int_to_words(high) + " " + name
            if rest:
                words += (" " if rest >= 100 else " and ") + int_to_words(rest)
            return words
    return _two(n)


def _year_to_words(n: int) -> str:
    high, low = divmod(n, 100)
    if low == 0:
        return int_to_words(n)
    if low < 10:
        return int_to_words(high) + " oh " + _ONES[low]
    return int_to_words(high) + " " + _two(low)


def _replace_number(m: "re.Match") -> str:
    raw = m.group(0)
    if "." in raw:
        whole, frac = raw.split(".", 1)
        whole_words = int_to_words(int(whole)) if whole else "zero"
        return f"{whole_words} point " + " ".join(_ONES[int(d)] for d in frac)
    n = int(raw)
    if len(raw) == 4 and 1900 <= n <= 2099:
        return _year_to_words(n)
    return int_to_words(n)


def _trim_pauses(text: str) -> str:
    text = text.replace("…", ", ")
    text = re.sub(r"\.{2,}", ", ", text)        # "..." -> short pause
    text = re.sub(r"\s*[—–]+\s*", ", ", text)   # dashes -> short pause
    text = re.sub(r"([!?])\1+", r"\1", text)    # "!!!" -> "!"
    text = re.sub(r"(?:\s*,\s*){2,}", ", ", text)
    text = re.sub(r"\s+([,.!?])", r"\1", text)  # no space before punctuation
    return text


def normalize_for_speech(text: str) -> str:
    if not text:
        return text
    text = _trim_pauses(text)
    text = text.replace("%", " percent").replace("&", " and ")
    text = re.sub(r"\d{1,3}(?:,\d{3})+",
                  lambda m: int_to_words(int(m.group(0).replace(",", ""))), text)
    text = re.sub(r"\d+(?:\.\d+)?", _replace_number, text)
    text = re.sub(r"\s{2,}", " ", text)
    return text.strip(" ,;:-—").strip()
