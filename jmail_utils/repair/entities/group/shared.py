"""Shared constants and scoring helpers for baseline participant grouping."""

from __future__ import annotations

import re

from rapidfuzz.distance import Levenshtein


def _levenshtein_distance(left: str, right: str) -> int:
    return int(Levenshtein.distance(left, right))

_EMAIL_PATTERN = re.compile(r"([A-Za-z0-9._%+\-=®]+@[A-Za-z0-9.-]+)", re.IGNORECASE)
_WHITESPACE_PATTERN = re.compile(r"\s+")
_ANGLE_BLOCK_PATTERN = re.compile(r"<[^>]*>")
_PAREN_BLOCK_PATTERN = re.compile(r"\([^)]*\)")
_HTML_TAG_PATTERN = re.compile(r"<[^>]+>")
_INCOMPLETE_ANGLE_PATTERN = re.compile(r"<[^>]*$")
_INCOMPLETE_BRACKET_PATTERN = re.compile(r"\[[^\]]*$")
_NOISE_NAME_KEYS = {
    "",
    "unknown",
    "redacted",
    "recipient redacted",
    "recipients redacted",
    "none shown redacted",
}
_PARTICLE_TOKENS = {"bin"}

# Explicit corpus-specific alias rules. These are intentionally names-layer rules rather than
# global sender normalization rules because they are useful for participant grouping and review,
# but would be too opinionated to apply to every sender normalization call in the repo.
_MANUAL_ALIAS_ROWS: tuple[tuple[str, str], ...] = (
    ("Wesley Groff", "Lesley Groff"),
    ("Joi Ito", "Joichi Ito"),
    ("Joi it", "Joichi Ito"),
    ("Jo it", "Joichi Ito"),
    ("Jo Ito", "Joichi Ito"),
    ("Joichi Ito", "Joichi Ito"),
    ("Jeff-key Epstein", "Jeffrey Epstein"),
    ("Jeff key Epstein", "Jeffrey Epstein"),
    ("Jefffrev E stem", "Jeffrey Epstein"),
    ("Jeffrey I", "Jeffrey Epstein"),
    ("Jeffrey I.", "Jeffrey Epstein"),
    ("Jeffrey I E.", "Jeffrey Epstein"),
    ("Jeffrey Ep", "Jeffrey Epstein"),
    ("Jeffrey Epste", "Jeffrey Epstein"),
    ("Jeffrey Epstien", "Jeffrey Epstein"),
    ("Rich Khan", "Richard Kahn"),
    ("Rich Kahn", "Richard Kahn"),
    ("Ich Kahn", "Richard Kahn"),
    ("Lesley Groll", "Lesley Groff"),
    ("Lesley Jee", "Lesley Groff"),
    ("Esley Groff", "Lesley Groff"),
    ("Lesley Gr", "Lesley Groff"),
    ("Lesley Groff II", "Lesley Groff"),
    ("Lesley Groff EIMI", "Lesley Groff"),
    ("Elanie Spinella", "Melanie Spinella"),
    ("AI Seckel", "Al Seckel"),
    ("Arnaby Marsh", "Barnaby Marsh"),
    ("Jonathn Farkas", "Jonathan Farkas"),
    ("Johnathan Farkas", "Jonathan Farkas"),
    ("La Visoski Larry", "Larry Visoski"),
    ("La Visoski Lan", "Larry Visoski"),
    ("La Visoski Lally", "Larry Visoski"),
    ("La Visoski Larryl", "Larry Visoski"),
    ("La Visoski", "Larry Visoski"),
    ("Larry Visos", "Larry Visoski"),
    ("SultanBin Sulayem", "Sultan Bin Sulayem"),
    ("Sultan Sulayem", "Sultan Bin Sulayem"),
    ("Mark L Epstein", "Mark Epstein"),
    ("Mark L. Epstein", "Mark Epstein"),
)
_MANUAL_SUBSTRING_RULES: tuple[tuple[str, str], ...] = (
    ("shuliak", "Karyna Shuliak"),
    ("izmo", "Mark Epstein"),
)
_MANUAL_PREFIX_RULES: tuple[tuple[str, str], ...] = (
    ("jeffrey ep", "Jeffrey Epstein"),
    ("jeffrey eps", "Jeffrey Epstein"),
)
_EMAIL_OWNER_OVERRIDES: dict[str, str] = {
    "jeevacation@gmail.com": "Jeffrey Epstein",
}

_NICKNAME_PREFIXES: dict[str, tuple[str, ...]] = {
    "rich": ("richard",),
    "joi": ("joichi",),
    "al": ("ai",),
    "ai": ("al",),
    "jonathn": ("jonathan",),
}
