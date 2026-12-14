"""Name and address normalization for entity matching.

The plan's core point: the joins decide how good the system is. Every
record (deed party, lobbying client, donor employer, vendor) reaches a DOS
entity by name plus address, so both are reduced to comparable keys here.

    normalize_entity_name("The Acme Holdings, L.L.C.")  -> "ACME HOLDINGS LLC"
    entity_match_key("The Acme Holdings, L.L.C.")       -> "ACME HOLDINGS"
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher

# Longest phrases first so "LIMITED LIABILITY COMPANY" wins over "COMPANY".
_SUFFIX_PHRASES = [
    ("PROFESSIONAL LIMITED LIABILITY COMPANY", "PLLC"),
    ("LIMITED LIABILITY COMPANY", "LLC"),
    ("LIMITED LIABILITY PARTNERSHIP", "LLP"),
    ("LIMITED PARTNERSHIP", "LP"),
    ("PROFESSIONAL CORPORATION", "PC"),
    ("INCORPORATED", "INC"),
    ("CORPORATION", "CORP"),
    ("COMPANY", "CO"),
    ("LIMITED", "LTD"),
]
# Dotted forms, matched before punctuation is stripped.
_DOTTED = [
    (r"\bP\.\s*L\.\s*L\.\s*C\.?", "PLLC"),
    (r"\bL\.\s*L\.\s*C\.?", "LLC"),
    (r"\bL\.\s*L\.\s*P\.?", "LLP"),
    (r"\bL\.\s*P\.?", "LP"),
    (r"\bP\.\s*C\.?", "PC"),
]
SUFFIXES = {"PLLC", "LLC", "LLP", "LP", "PC", "INC", "CORP", "CO", "LTD"}
_NOISE = {"THE"}

_ADDRESS_WORDS = {
    "STREET": "ST", "AVENUE": "AVE", "AV": "AVE", "ROAD": "RD", "BOULEVARD": "BLVD",
    "DRIVE": "DR", "LANE": "LN", "PLACE": "PL", "COURT": "CT", "PARKWAY": "PKWY",
    "TURNPIKE": "TPKE", "HIGHWAY": "HWY", "EXPRESSWAY": "EXPY", "TERRACE": "TER",
    "PLAZA": "PLZ", "SQUARE": "SQ", "CIRCLE": "CIR", "SUITE": "STE", "FLOOR": "FL",
    "FLR": "FL", "APARTMENT": "APT", "ROOM": "RM", "BUILDING": "BLDG",
    "NORTH": "N", "SOUTH": "S", "EAST": "E", "WEST": "W",
    "FIRST": "1ST", "SECOND": "2ND", "THIRD": "3RD", "FOURTH": "4TH", "FIFTH": "5TH",
}


def _ascii_upper(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    return text.encode("ascii", "ignore").decode().upper()


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def normalize_entity_name(name: str) -> str:
    s = _ascii_upper(name)
    for pattern, repl in _DOTTED:
        s = re.sub(pattern, f" {repl} ", s)
    s = s.replace("&", " AND ")
    s = re.sub(r"[^A-Z0-9 ]+", " ", s)
    s = _squash(s)
    for phrase, abbr in _SUFFIX_PHRASES:
        s = re.sub(rf"\b{phrase}\b", abbr, s)
    tokens = s.split()
    while tokens and tokens[0] in _NOISE:
        tokens = tokens[1:]
    return " ".join(tokens)


def split_suffix(name: str) -> tuple[str, str | None]:
    """Return (base, suffix) from a name already normalized."""
    tokens = name.split()
    if len(tokens) > 1 and tokens[-1] in SUFFIXES:
        return " ".join(tokens[:-1]), tokens[-1]
    return name, None


def entity_match_key(name: str) -> str:
    """Blocking key: normalized name without its legal-form suffix."""
    base, _ = split_suffix(normalize_entity_name(name))
    return base


def normalize_address(address: str) -> str:
    s = _ascii_upper(address)
    s = s.replace("#", " STE ")
    s = re.sub(r"[^A-Z0-9 ]+", " ", s)
    tokens = [_ADDRESS_WORDS.get(t, t) for t in _squash(s).split()]
    out = " ".join(tokens)
    out = re.sub(r"\b(\d{5})\s?\d{4}\b", r"\1", out)  # ZIP+4 -> ZIP
    return out


@dataclass(frozen=True)
class PersonName:
    last: str
    first: str
    middle: str = ""

    @property
    def key(self) -> str:
        return f"{self.last}|{self.first}|{self.middle[:1]}"


_PERSON_SUFFIX = {"JR", "SR", "II", "III", "IV", "ESQ", "MD", "PHD"}


def normalize_person_name(name: str) -> PersonName:
    """Parse "LAST, FIRST M" (ACRIS, BOE) or "First M Last" forms."""
    s = _ascii_upper(name)
    if "," in s:
        last, _, rest = s.partition(",")
        last_tokens = re.sub(r"[^A-Z ]+", " ", last).split()
        rest_tokens = [t for t in re.sub(r"[^A-Z ]+", " ", rest).split() if t not in _PERSON_SUFFIX]
    else:
        tokens = [t for t in re.sub(r"[^A-Z ]+", " ", s).split() if t not in _PERSON_SUFFIX]
        if not tokens:
            return PersonName("", "")
        last_tokens, rest_tokens = tokens[-1:], tokens[:-1]
    last = " ".join(last_tokens)
    first = rest_tokens[0] if rest_tokens else ""
    middle = " ".join(rest_tokens[1:])
    return PersonName(last, first, middle)


def looks_like_entity(name: str) -> bool:
    n = normalize_entity_name(name)
    _, suffix = split_suffix(n)
    return suffix is not None or bool(re.search(r"\b(TRUST|BANK|ASSOCIATES|HOLDINGS|REALTY|PARTNERS|GROUP|FUND)\b", n))


def name_similarity(a: str, b: str) -> float:
    """0..1 similarity of two entity names, ignoring legal-form suffixes and word order."""
    ka, kb = entity_match_key(a), entity_match_key(b)
    if not ka or not kb:
        return 0.0
    if ka == kb:
        return 1.0
    sorted_a = " ".join(sorted(ka.split()))
    sorted_b = " ".join(sorted(kb.split()))
    return max(SequenceMatcher(None, ka, kb).ratio(), SequenceMatcher(None, sorted_a, sorted_b).ratio())
