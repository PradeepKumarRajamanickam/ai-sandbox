from __future__ import annotations

from typing import Any

from poc_types import ResolveTrace


def assemble(spec: dict[str, Any], trace: ResolveTrace) -> str:
    resolved_order = trace.assembly_order
    params: list[dict[str, str]] = spec["params"]  # type: ignore[assignment]
    sig_params = ", ".join(f"{p['name']}: {p['type']}" for p in params)
    header = (f"def {spec['name']}({sig_params}) "
              f"-> {spec['return_type']}:")
    lines: list[str] = [header]
    if not resolved_order:
        lines.append("    pass")
    else:
        for entry in resolved_order:
            lines.append(f"    {entry['name']} = {entry['expr']}")
        lines.append("    return result")
    return "\n".join(lines)


def check_syntax(code: str) -> str | None:
    try:
        compile(code, "<generated>", "exec")
    except SyntaxError as e:
        return str(e)
    return None
