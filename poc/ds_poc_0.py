"""
poc.py — Reverse-resolution codegen POC (simplified, take 2)

Single-file, plain functions, statically typed.
Resolves a stateless Python function backwards from its return value.

Usage:
    python poc.py --model /path/to/model.gguf
"""

from __future__ import annotations

import argparse
import json
import keyword
import re
import sys
import time
from typing import Any

from llama_cpp import Llama


# ---------------------------------------------------------------------------
# constants
# ---------------------------------------------------------------------------

SEP_STEP: str = "─" * 60
SEP_FINAL: str = "═" * 60
MAX_NEW_INPUTS: int = 3
PLACEHOLDER_RE: re.Pattern[str] = re.compile(r"\$(\d+)")
ASSIGN_RE: re.Pattern[str] = re.compile(r"(?<![=!<>:])=(?!=)")
RESERVED_NAMES: set[str] = {
    "sum", "len", "min", "max", "abs", "int", "float", "str", "list",
    "dict", "set", "tuple", "bool", "bytes", "filter", "map", "zip",
    "range", "enumerate", "sorted", "reversed", "any", "all", "print",
    "round", "pow", "divmod",
}


# ---------------------------------------------------------------------------
# logging helpers (streamed, flushed)
# ---------------------------------------------------------------------------

def log(msg: str = "") -> None:
    print(msg, flush=True)


def hr(char: str = "─", width: int = 60) -> None:
    log(char * width)


def hdr(title: str) -> None:
    hr("═")
    log(title)
    hr("═")


def step_hdr(n: int, var: dict[str, str], params: list[dict[str, str]],
             resolved: dict[str, dict[str, Any]]) -> None:
    hr(SEP_STEP[0])
    log(f"[step {n}] resolve '{var['name']}'  type={var['type']}")
    log(f"         descr: {var['descr']}")
    plist = ", ".join(f"{p['name']}: {p['type']}" for p in params) or "(none)"
    log(f"         known params: {plist}")
    rlist = ", ".join(f"{k}: {v['type']}" for k, v in resolved.items()) or "(none)"
    log(f"         resolved so far: {rlist}")
    log("")


def log_prompt(label: str, text: str) -> None:
    log(f"  ── {label} ──")
    for line in text.splitlines() or [""]:
        log(f"      {line}")
    log("")


def log_reply(raw: str, verbose: bool) -> None:
    log(f"  ← model replied ({len(raw)} chars)")
    if verbose:
        log("  raw:")
        for line in raw.splitlines() or [""]:
            log(f"      {line}")
    log("")


def log_timing(elapsed: float, prompt_tokens: int | None,
               completion_tokens: int | None) -> None:
    parts = [f"elapsed: {elapsed:.2f}s"]
    if prompt_tokens is not None:
        parts.append(f"prompt_tokens: {prompt_tokens}")
    if completion_tokens is not None:
        parts.append(f"completion_tokens: {completion_tokens}")
    if completion_tokens and elapsed > 0:
        parts.append(f"tok/s: {completion_tokens / elapsed:.1f}")
    log("  ⏱  " + "  ".join(parts))
    log("")


def log_error(msg: str) -> None:
    log(f"  ✗ {msg}")


def log_abort(msg: str) -> None:
    hr("─")
    log(f"ABORT: {msg}")
    hr("─")


# ---------------------------------------------------------------------------
# prompts
# ---------------------------------------------------------------------------

def build_system_prompt() -> str:
    return (
        "You resolve ONE variable at a time for a Python function.\n"
        "Given a target variable (name, type, description), the function "
        "parameters, and any already-resolved variables, return ONE Python "
        "expression that computes the target, plus up to 3 new inputs that "
        "the expression depends on.\n"
        "\n"
        "Rules:\n"
        "- Exactly one expression. No statements, no assignments.\n"
        "- The expression must NOT contain '=' (it is a value, not a "
        "statement).\n"
        "- Comprehensions are allowed.\n"
        "- Function params are already available; do NOT list them in "
        "new_inputs. Use their real names directly in the expression.\n"
        "- Only list variables in new_inputs that are NOT function params "
        "and NOT already resolved.\n"
        "- If the expression needs no new variables, return an empty "
        "new_inputs array.\n"
        "- At most 3 new_inputs.\n"
        "- Every new_input must have: var_name, type, descr.\n"
        "- var_name is a SUGGESTED readable name; the system may rename it.\n"
        "- In the expression, refer to each new input by $0, $1, $2 in the "
        "order they appear in new_inputs. Refer to function params by their "
        "real names.\n"
        "- Types are plain Python types (e.g. float, str, list[float]).\n"
        "- Do not invent inputs you do not need.\n"
        "\n"
        "Output STRICT JSON, no prose:\n"
        "{\n"
        '  "expression": "...",\n'
        '  "new_inputs": [\n'
        '    {"var_name": "...", "type": "...", "descr": "..."}\n'
        "  ]\n"
        "}"
    )


def build_user_prompt(spec: dict[str, Any], var: dict[str, str],
                      params: list[dict[str, str]],
                      resolved: dict[str, dict[str, Any]]) -> str:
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
    lines.append("Already resolved (name: type):")
    if resolved:
        for name, info in resolved.items():
            lines.append(f"  - {name}: {info['type']}")
    else:
        lines.append("  (none)")
    lines.append("")
    lines.append("Now resolve:")
    lines.append(f"  name: {var['name']}")
    lines.append(f"  type: {var['type']}")
    lines.append(f"  descr: {var['descr']}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# names
# ---------------------------------------------------------------------------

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


# ---------------------------------------------------------------------------
# llm
# ---------------------------------------------------------------------------

def load_model(args: argparse.Namespace) -> Llama:
    log(f"loading model: {args.model}")
    log(f"  n_ctx={args.n_ctx}  n_gpu_layers={args.n_gpu_layers}  "
        f"temperature={args.temperature}")
    t0 = time.perf_counter()
    llm = Llama(
        model_path=args.model,
        n_ctx=args.n_ctx,
        n_gpu_layers=args.n_gpu_layers,
        verbose=False,
    )
    elapsed = time.perf_counter() - t0
    log(f"model loaded in {elapsed:.2f}s.")
    log("")
    return llm


def call_llm(llm: Llama, system: str, user: str,
             temperature: float) -> tuple[str, int | None, int | None, float]:
    t0 = time.perf_counter()
    resp: dict[str, Any] = llm.create_chat_completion(
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        temperature=temperature,
    )
    elapsed = time.perf_counter() - t0
    content: str = resp["choices"][0]["message"]["content"]
    usage = resp.get("usage") or {}
    pt = usage.get("prompt_tokens")
    ct = usage.get("completion_tokens")
    return content, pt, ct, elapsed


def extract_json(text: str) -> dict[str, Any] | None:
    """Find the first balanced {...} block and parse it."""
    start = text.find("{")
    if start == -1:
        return None
    depth = 0
    in_str = False
    esc = False
    for i in range(start, len(text)):
        ch = text[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                block = text[start:i + 1]
                try:
                    obj = json.loads(block)
                except json.JSONDecodeError:
                    return None
                if isinstance(obj, dict):
                    return obj
                return None
    return None


# ---------------------------------------------------------------------------
# resolve loop
# ---------------------------------------------------------------------------

def validate_step(obj: dict[str, Any]) -> tuple[str, list[dict[str, str]]] | None:
    expr = obj.get("expression")
    if not isinstance(expr, str) or not expr.strip():
        return None
    expr = expr.strip()
    if "\n" in expr:
        return None
    if expr.startswith("return "):
        return None
    if ASSIGN_RE.search(expr):
        return None
    new_inputs = obj.get("new_inputs", [])
    if not isinstance(new_inputs, list):
        return None
    if len(new_inputs) > MAX_NEW_INPUTS:
        return None
    cleaned: list[dict[str, str]] = []
    for ni in new_inputs:
        if not isinstance(ni, dict):
            return None
        name = ni.get("var_name")
        typ = ni.get("type")
        descr = ni.get("descr")
        if not all(isinstance(x, str) and x.strip()
                   for x in (name, typ, descr)):
            return None
        cleaned.append({"var_name": name, "type": typ, "descr": descr})
    return expr, cleaned


def resolve_all(llm: Llama, spec: dict[str, Any], args: argparse.Namespace
                ) -> list[dict[str, Any]] | None:
    params: list[dict[str, str]] = spec["params"]  # type: ignore[assignment]
    param_names: set[str] = {p["name"] for p in params}
    used_names: set[str] = set(param_names) | {"result"}

    stack: list[dict[str, str]] = [{
        "name": "result",
        "type": spec["return_type"],  # type: ignore[assignment]
        "descr": spec["descr"],       # type: ignore[assignment]
    }]
    resolved: dict[str, dict[str, Any]] = {}
    resolved_order: list[dict[str, Any]] = []
    system = build_system_prompt()
    step_n = 0

    while stack:
        var = stack.pop()
        name = var["name"]

        if name in param_names:
            log(f"[skip] '{name}' is a function param (leaf).")
            continue

        if name in resolved:
            if resolved[name]["type"] == var["type"]:
                log(f"[skip] '{name}' already resolved, type matches.")
                continue
            log_abort(f"'{name}' reused with different type: "
                      f"{resolved[name]['type']} vs {var['type']}")
            return None

        step_n += 1
        step_hdr(step_n, var, params, resolved)
        user = build_user_prompt(spec, var, params, resolved)

        log_prompt("SYSTEM PROMPT", system)
        log_prompt("USER PROMPT", user)
        log("  → asking model...")

        raw, pt, ct, elapsed = call_llm(llm, system, user, args.temperature)

        log_timing(elapsed, pt, ct)
        log_reply(raw, args.verbose)

        obj = extract_json(raw)
        if obj is None:
            log_error("JSON parse failed (no valid {...} found)")
            log_abort("could not parse model output")
            return None

        parsed = validate_step(obj)
        if parsed is None:
            log_error("validation failed (expression/new_inputs malformed)")
            log_abort("invalid step output")
            return None

        expr_raw, new_inputs = parsed

        # assign canonical names for each new input.
        # if the suggested name matches a function param, keep it verbatim
        # so it stays a leaf and does not get pushed for resolution.
        names: list[str] = []
        for i, ni in enumerate(new_inputs):
            sug = ni["var_name"]
            if sug in param_names:
                canonical = sug
            else:
                canonical = pick_unique_name(
                    sug, used_names, f"v{step_n}_{i}"
                )
            names.append(canonical)
            ni["canonical"] = canonical

        expr, err = substitute_placeholders(expr_raw, names)
        if err is not None:
            log_error(err)
            log_abort("bad placeholder reference")
            return None

        log("  parsed expression:")
        log(f"      raw:        {expr_raw}")
        if expr_raw != expr:
            log(f"      substituted: {expr}")
        if new_inputs:
            log(f"  new inputs ({len(new_inputs)}):")
            for i, ni in enumerate(new_inputs):
                leaf = " (param, leaf)" if ni["canonical"] in param_names else ""
                log(f"      ${i} -> {ni['canonical']}  "
                    f"(suggested '{ni['var_name']}', type={ni['type']}){leaf}")
        else:
            log("  new inputs (0):")
        log("")

        resolved[name] = {
            "type": var["type"],
            "expr": expr,
            "deps": list(names),
        }
        resolved_order.append({"name": name, **resolved[name]})

        if len(resolved_order) > args.max_lines:
            log_abort(f"exceeded max_lines={args.max_lines}")
            return None

        for i in range(len(new_inputs) - 1, -1, -1):
            ni = new_inputs[i]
            canonical = ni["canonical"]
            if canonical in param_names or canonical in resolved:
                continue
            stack.append({
                "name": canonical,
                "type": ni["type"],
                "descr": ni["descr"],
            })

    return resolved_order


# ---------------------------------------------------------------------------
# assembly
# ---------------------------------------------------------------------------

def assemble(spec: dict[str, Any], resolved_order: list[dict[str, Any]]) -> str:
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


# ---------------------------------------------------------------------------
# spec
# ---------------------------------------------------------------------------

def build_spec() -> dict[str, Any]:
    return {
        "name": "add",
        "descr": "Return the sum of two numbers.",
        "params": [
            {"name": "a", "type": "float", "descr": "first number"},
            {"name": "b", "type": "float", "descr": "second number"},
        ],
        "return_type": "float",
    }


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Reverse-resolution codegen POC")
    p.add_argument("--model", required=True, help="path to GGUF model file")
    p.add_argument("--n-ctx", type=int, default=2048)
    p.add_argument("--n-gpu-layers", type=int, default=-1,
                   help="layers offloaded to GPU; -1 = all (iGPU/Metal)")
    p.add_argument("--temperature", type=float, default=0.1)
    p.add_argument("--max-lines", type=int, default=30)
    p.add_argument("--verbose", action="store_true",
                   help="print raw model output")
    return p.parse_args()


def main() -> None:
    args = parse_args()
    spec = build_spec()

    hdr("SPEC")
    log(f"name:        {spec['name']}")
    log(f"descr:       {spec['descr']}")
    for p in spec["params"]:  # type: ignore[union-attr]
        log(f"param:       {p['name']}: {p['type']} — {p['descr']}")
    log(f"return_type: {spec['return_type']}")
    log("")

    llm = load_model(args)

    hdr("RESOLVE")
    t_all = time.perf_counter()
    resolved_order = resolve_all(llm, spec, args)
    total_elapsed = time.perf_counter() - t_all
    if resolved_order is None:
        sys.exit(1)

    hdr("GENERATED FUNCTION")
    code = assemble(spec, resolved_order)
    log(code)
    hr(SEP_FINAL[0])
    log(f"total resolve time: {total_elapsed:.2f}s")
    log("")

    try:
        compile(code, "<generated>", "exec")
        log("syntax check: OK")
    except SyntaxError as e:
        log(f"syntax check: FAILED — {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()