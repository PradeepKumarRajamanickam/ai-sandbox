from __future__ import annotations

import re

PLACEHOLDER_RE: re.Pattern[str] = re.compile(r"\$(\d+)")


def substitute_placeholders(
    expr: str, names: list[str]
) -> tuple[str, str | None]:
    for m in PLACEHOLDER_RE.finditer(expr):
        idx = int(m.group(1))
        if idx >= len(names):
            return expr, (f"expression references ${idx} but only "
                          f"{len(names)} new_inputs listed")
    def repl(m: re.Match[str]) -> str:
        return names[int(m.group(1))]
    return PLACEHOLDER_RE.sub(repl, expr), None
