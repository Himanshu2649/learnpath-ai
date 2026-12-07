"""Invite codes for tutor sharing (Option B): 12 characters from an alphabet without
look-alikes (no 0/O, 1/I/L, U), about 59 bits: far beyond guessing within the join limit.
Shown as XXXX-XXXX-XXXX; typed codes are normalised (case, spaces, dashes)."""

import re
import secrets

ALPHABET = "ABCDEFGHJKMNPQRSTVWXYZ23456789"
LENGTH = 12


def new_code() -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(LENGTH))


def normalize(typed: str) -> str:
    return re.sub(r"[\s-]+", "", typed or "").upper()


def display(code: str | None) -> str | None:
    return None if code is None else "-".join(code[i:i + 4] for i in range(0, len(code), 4))
