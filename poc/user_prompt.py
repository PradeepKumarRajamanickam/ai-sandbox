from __future__ import annotations

from typing import Any


def build_user_prompt(spec: dict[str, Any], var: dict[str, str],
                      params: list[dict[str, str]]) -> str:
    lines: list[str] = []
    lines.append(f"Function: {spec['name']}")
    lines.append(f"Summary: {spec['descr']}")
    lines.append(f"Return type: {spec['return_type']}")
    lines.append("")
    lines.append("Function params:")
    if params:
        for p in params:
            lines.append(f"  - {p['name']}: {p['type']} — {p['descr']}")
    else:
        lines.append("  (none)")
    lines.append("")
    is_top = var["name"] == "result"
    if is_top:
        lines.append("Now resolve the function's return value:")
    else:
        lines.append("Now resolve this intermediate value:")
    lines.append(f"  name: {var['name']}")
    lines.append(f"  type: {var['type']}")
    lines.append(f"  descr: {var['descr']}")
    return "\n".join(lines)
