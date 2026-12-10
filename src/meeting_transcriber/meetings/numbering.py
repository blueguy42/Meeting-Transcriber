"""How the other speakers are counted: "Others 1, 2, 3", "Others A, B, C" or "Others I, II, III"."""

import re

from ..settings.rules import DEFAULT_NUMBERING as DEFAULT, NUMBERING_STYLES as STYLES
_ROMAN = ((1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"), (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I"))
_SHAPE = {"numbers": r"\d+", "letters": r"[A-Z]{1,2}", "roman": r"[IVXLCDM]+"}


def write(n: int, style: str = DEFAULT) -> str:
    """1 -> "1", "A" or "I". After Z comes AA."""
    if style == "letters":
        out = ""
        while n > 0:
            n, rest = divmod(n - 1, 26)
            out = chr(ord("A") + rest) + out
        return out
    if style == "roman":
        out = ""
        for value, sign in _ROMAN:
            count, n = divmod(n, value)
            out += sign * count
        return out
    return str(n)


def read(text: str, style: str = DEFAULT) -> int | None:
    """The number that `text` writes in this style, or None if it is not one ("IIII" is not)."""
    if not re.fullmatch(_SHAPE.get(style, _SHAPE[DEFAULT]), text):
        return None
    if style == "letters":
        n = 0
        for c in text:
            n = n * 26 + ord(c) - ord("A") + 1
        return n
    if style == "roman":
        n, rest = 0, text
        for value, sign in _ROMAN:
            while rest.startswith(sign):
                n, rest = n + value, rest[len(sign):]
        return n if not rest and write(n, style) == text else None
    return int(text)
