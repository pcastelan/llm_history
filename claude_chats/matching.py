import re
from typing import Iterable

_ASTRAL = re.compile("[\U00010000-\U0010FFFF]")


def fold(text: str) -> str:
    lowered = text.lower()
    if len(lowered) == len(text):
        return lowered
    return "".join(low if len(low := c.lower()) == 1 else c for c in text)


def is_blank_query(query: str) -> bool:
    return not query.replace("\x00", "").strip()


def _needle(query: str) -> str:
    if is_blank_query(query):
        return ""
    return fold(query.replace("\x00", ""))


def _encode(text: str) -> bytes:
    return text.encode("utf-8", "surrogatepass")


def find_matches(text: str, query: str) -> list[tuple[int, int]]:
    needle = _needle(query)
    if not needle:
        return []
    haystack = fold(text)
    size = len(needle)
    has_astral = _ASTRAL.search(text) is not None
    matches = []
    pos = 0
    shift = 0
    while (start := haystack.find(needle, pos)) >= 0:
        end = start + size
        if has_astral:
            shift += len(_ASTRAL.findall(text, pos, start))
            inner = len(_ASTRAL.findall(text, start, end))
            matches.append((start + shift, end + shift + inner))
            shift += inner
        else:
            matches.append((start, end))
        pos = end
    return matches


def make_haystack(texts: Iterable[str]) -> bytes:
    return _encode(fold("\x00".join(texts)))


def count_matches(haystack: bytes, query: str) -> int:
    needle = _needle(query)
    if not needle:
        return 0
    return haystack.count(_encode(needle))
