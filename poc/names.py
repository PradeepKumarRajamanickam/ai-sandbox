from __future__ import annotations

import keyword

RESERVED_NAMES: set[str] = {
    "sum", "len", "min", "max", "abs", "int", "float", "str", "list",
    "dict", "set", "tuple", "bool", "bytes", "filter", "map", "zip",
    "range", "enumerate", "sorted", "reversed", "any", "all", "print",
    "round", "pow", "divmod",
}


def sanitize_name(suggested: str, fallback: str) -> str:
    cleaned = "".join(
        c if (c.isalnum() or c == "_") else "_" for c in suggested.strip()
    )
    if not cleaned or cleaned[0].isdigit():
        return fallback
    return cleaned


def pick_unique_name(suggested: str, used: set[str], fallback: str) -> str:
    base = sanitize_name(suggested, fallback)
    candidate = base
    i = 1
    while (candidate in used
           or keyword.iskeyword(candidate)
           or candidate in RESERVED_NAMES):
        candidate = f"{base}_{i}"
        i += 1
    used.add(candidate)
    return candidate
