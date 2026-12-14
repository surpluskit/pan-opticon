"""Find NY State bill print numbers in free text (lobbying subjects, notes).

This is the exact join from a lobbying filing to a bill. Lobbyists write the
numbers many ways: "S1234", "S.1234-A", "A 5678B", "Senate Bill 1234",
"Assembly Bill No. 5678". All become the Open Legislation form: S1234A.
"""

from __future__ import annotations

import re

_PATTERN = re.compile(
    r"""
    (?<![A-Za-z0-9])
    (?P<chamber>
        (?i:SENATE\s+BILL(?:\s+NO\.?)?) | (?i:ASSEMBLY\s+BILL(?:\s+NO\.?)?) |
        SB | AB | S | A          # bare letters must be capitals: "a 2024 report" is not a bill
    )
    [\s.\-#:]*
    (?P<num>\d{1,5})
    (?:-?(?P<amend>[A-Z])(?![A-Za-z0-9]))?
    (?![0-9])
    """,
    re.VERBOSE,
)


def find_bill_numbers(text: str) -> list[str]:
    found: list[str] = []
    for m in _PATTERN.finditer(text or ""):
        chamber = m.group("chamber").upper()
        prefix = "S" if chamber.startswith("S") else "A"
        number = str(int(m.group("num")))
        amend = (m.group("amend") or "").upper()
        print_no = f"{prefix}{number}{amend}"
        if print_no not in found:
            found.append(print_no)
    return found


def base_print_no(print_no: str) -> str:
    """S1234A -> S1234 (amendments share the base bill)."""
    return re.sub(r"[A-Z]$", "", print_no) if re.match(r"^[SA]\d+[A-Z]$", print_no) else print_no
