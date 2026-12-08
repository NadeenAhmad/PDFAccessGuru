"""Shortening a text without ever cutting a sentence (1.1.9).

Texts the tool writes (picture, formula and link descriptions, titles) and texts it quotes in the report or on the
review page are shortened only by leaving out whole sentences at the end. If even the first sentence is longer than
the limit, that sentence is kept complete: a description that is too long is better than one that stops in the middle.
"""

from __future__ import annotations

import re

# A sentence ends with . ! ? (or 。) followed by a space and a capital letter, a digit or an opening quote,
# but not after common abbreviations ("Fig. 3", "e.g. the", "Dr. Smith") or a single initial ("J. Smith").
_END = re.compile(r"(?<=[.!?。])\s+(?=[\"'“„‘«(\[]?[A-ZÄÖÜÀ-Þ0-9])")
_ABBREVIATIONS = {
    "fig", "figs", "abb", "tab", "tbl", "eq", "eqs", "no", "nr", "vol", "pp", "p", "ch", "sec", "ref", "refs",
    "e.g", "i.e", "etc", "vs", "cf", "ca", "approx", "dr", "prof", "mr", "mrs", "ms", "st", "jr", "sr", "inc", "ltd",
    "z.b", "u.a", "bzw", "bspw", "ggf", "usw", "vgl", "s", "d.h", "evtl", "inkl", "max", "min", "mio", "mrd",
}


def sentences(text: str) -> list[str]:
    """The text split into sentences (spaces inside a sentence are kept as they are)."""
    parts, start = [], 0
    for match in _END.finditer(text):
        before = text[start:match.start()]
        last_word = before.rsplit(None, 1)[-1].rstrip(".!?。").lower() if before.split() else ""
        if last_word in _ABBREVIATIONS or (len(last_word) == 1 and last_word.isalpha()):
            continue
        parts.append(before)
        start = match.end()
    parts.append(text[start:])
    return [part for part in parts if part.strip()]


def whole_sentences(text: str, limit: int) -> str:
    """The text if it fits the limit, else the whole sentences at its start that fit; never cut inside a sentence
    (if the first sentence alone is longer than the limit, it is kept complete)."""
    text = text.strip()
    if len(text) <= limit:
        return text
    parts = sentences(text)
    if not parts:
        return text
    kept = parts[0]
    for part in parts[1:]:
        candidate = f"{kept} {part}"
        if len(candidate) > limit:
            break
        kept = candidate
    return kept
