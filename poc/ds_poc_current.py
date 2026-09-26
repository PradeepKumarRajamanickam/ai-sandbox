"""
poc.py — Reverse-resolution codegen POC (simplified, take 4)

Single-file, plain functions, statically typed.
Resolves a stateless Python function backwards from its return value.

Usage:
    python poc.py --model /path/to/model.gguf              # latest rung
    python poc.py --model /path/to/model.gguf --rung 2     # specific rung

Design notes:
  - Fallbacks are expressed as inline literals by the model, driven by the
    spec's prose. There is no structured default_return field. Per-expression
    fallbacks with *different* values in one chain are a stated non-goal.
  - Preconditions are the contract: a spec that does not name a fallback is
    assumed to hold on all valid inputs; a runtime crash on a precondition
    violation is correct behavior, not a codegen bug.
  - Examples in the system prompt deliberately use domains that do NOT match
    any ladder rung, to avoid nearest-neighbor retrieval of a whole example
    on every step (see take 3 log: Example 3 was a crib for rung 3b and the
    model retrieved it verbatim at every depth).
  - Cycle guard in resolve_all aborts fast on self-referential steps instead
    of letting the loop runaway until max_lines.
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


def log_warn(msg: str) -> None:
    log(f"  ⚠ {msg}")


def log_abort(msg: str) -> None:
    hr("─")
    log(f"ABORT: {msg}")
    hr("─")


# ---------------------------------------------------------------------------
# prompts
# ---------------------------------------------------------------------------

def build_system_prompt() -> str:
    return (
        "ROLE\n"
        "You resolve ONE target value at a time for a Python function, "
        "working backwards from the return value.\n"
        "\n"
        "CONTEXT\n"
        "You are given the function's name, summary, and return type; its "
        "params (already in scope); and the target variable you must compute "
        "now. Each target is resolved independently: if the target needs an "
        "intermediate value, you declare it as a new input and it will be "
        "resolved in its own later step.\n"
        "\n"
        "TASK\n"
        "Express the target as ONE Python expression.\n"
        "Two shapes are possible:\n"
        "  (a) the expression uses only function params (and names already "
        "in scope); new_inputs is [].\n"
        "  (b) the expression needs brand-new intermediate values; declare "
        "them in new_inputs and refer to them as $0, $1, $2 in the order "
        "listed.\n"
        "\n"
        "RULES\n"
        "1. The expression MUST be valid Python, a single value: no '=', no "
        "'return', no statements. Comprehensions are allowed.\n"
        "2. Function params are IN SCOPE. Refer to them by their real names. "
        "Never redeclare a param in new_inputs.\n"
        "3. new_inputs is ONLY for brand-new intermediates that are neither "
        "params nor already in scope. If none are needed, return [].\n"
        "4. At most 3 new_inputs. Do not declare inputs the expression does "
        "not use.\n"
        "5. Each new input has exactly: var_name (suggested readable name), "
        "type (plain Python type), descr (short description).\n"
        "6. Never introduce raise, try/except, or a Result wrapper. If the "
        "summary names a fallback value for undefined input, express it as a "
        "literal inside the expression, e.g. `max($0) if $0 else 0`. If the "
        "summary names no fallback, assume the precondition holds and emit "
        "the direct form. Never invent a fallback the summary did not name.\n"
        "7. If the target's descr reads like a filter or projection of a "
        "param (e.g. \"positive readings\", \"even numbers from nums\"), "
        "the expression is a comprehension over that param and new_inputs "
        "must be []. Do not declare the target's own descr as a new input.\n"
        "\n"
        "EXAMPLES\n"
        "\n"
        "Example 1 - target uses only params:\n"
        "  params: a: float, b: float\n"
        "  target: result: float = sum of a and b\n"
        "  output:\n"
        '  {"expression": "a + b", "new_inputs": []}\n'
        "\n"
        "Example 2 - target needs one intermediate:\n"
        "  params: values: list[float]\n"
        "  target: result: float = average of the positive values\n"
        "  output:\n"
        '  {"expression": "sum($0) / len($0)",\n'
        '   "new_inputs": [\n'
        '     {"var_name": "positives", "type": "list[float]",\n'
        '      "descr": "positive values from values"}\n'
        "   ]}\n"
        "\n"
        "Example 3 - target needs one intermediate and a named fallback:\n"
        "  params: readings: list[float]\n"
        "  target: result: float = highest positive reading, or 0.0 if none\n"
        "  output:\n"
        '  {"expression": "max($0) if $0 else 0.0",\n'
        '   "new_inputs": [\n'
        '     {"var_name": "positive_readings", "type": "list[float]",\n'
        '      "descr": "positive readings from readings"}\n'
        "   ]}\n"
        "\n"
        "Example 4 - target is an intermediate whose descr is a filter:\n"
        "  params: readings: list[float]\n"
        "  target: positive_readings: list[float] = positive readings\n"
        "  output:\n"
        '  {"expression": "[x for x in readings if x > 0]",\n'
        '   "new_inputs": []}\n'
        "\n"
        "OUTPUT\n"
        "Strict JSON only, no prose, no markdown fences:\n"
        '{"expression": "...", "new_inputs": []}\n'
    )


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
    if not is_top:
        lines.append("")
        lines.append("Its expression must compute this value from the "
                     "function params. If it can be computed directly "
                     "from a param, new_inputs must be [].")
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
        user = build_user_prompt(spec, var, params)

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
                log_warn(f"model listed param '{sug}' in new_inputs; "
                         f"treating as leaf")
            else:
                canonical = pick_unique_name(
                    sug, used_names, f"v{step_n}_{i}"
                )
            names.append(canonical)
            ni["canonical"] = canonical

        # cycle guard: a new input whose canonical name equals the current
        # target, or whose descr matches the current target's descr, means
        # the model declared the target as its own dependency. Abort fast
        # instead of running away until max_lines.
        for ni in new_inputs:
            if (ni["canonical"] == name
                    or ni["descr"].strip() == var["descr"].strip()):
                log_error(f"cycle: step {step_n} declares '{ni['canonical']}' "
                          f"whose descr matches target '{name}'")
                log_abort("self-referential step")
                return None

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

    # Resolution is preorder DFS over the dep tree: a parent is popped and
    # appended before its children. Reverse to get deps-first order for
    # assembly (every descendant before its ancestors).
    resolved_order.reverse()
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
# spec ladder
#
# Rungs 3a and 3b are twins: same target, different contract.
#   3a — precondition, no fallback in prose. Two-step path preserved.
#   3b — fallback named in prose. Model inlines the literal.
# Run them back to back and watch for a leak: 3a must NOT grow an `else`
# branch just because 3b trained the model to.
#
# Non-goal: per-expression fallbacks with *different* values in one chain.
# Not exercised by any rung; revisit only when a rung forces it.
# ---------------------------------------------------------------------------

LADDER: list[dict[str, Any]] = [
    # rung 1
    {
        "name": "add",
        "descr": "Return the sum of two numbers.",
        "params": [
            {"name": "a", "type": "float", "descr": "first number"},
            {"name": "b", "type": "float", "descr": "second number"},
        ],
        "return_type": "float",
    },
    # rung 2
    {
        "name": "average_positive",
        "descr": "Return the average of the positive numbers in nums.",
        "params": [
            {"name": "nums", "type": "list[float]",
             "descr": "list of numbers"},
        ],
        "return_type": "float",
    },
    # rung 3a — precondition
    {
        "name": "max_even_pre",
        "descr": "Return the largest even number in nums. "
                 "Assume nums contains at least one even number.",
        "params": [
            {"name": "nums", "type": "list[int]",
             "descr": "list of integers"},
        ],
        "return_type": "int",
    },
    # rung 3b — fallback named in prose
    {
        "name": "max_even",
        "descr": "Return the largest even number in nums, or 0 if there "
                 "are none.",
        "params": [
            {"name": "nums", "type": "list[int]",
             "descr": "list of integers"},
        ],
        "return_type": "int",
    },
]


def build_spec(rung: int | None = None) -> dict[str, Any]:
    if rung is None:
        rung = len(LADDER)
    if rung < 1 or rung > len(LADDER):
        raise SystemExit(f"--rung must be in 1..{len(LADDER)}")
    return LADDER[rung - 1]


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
    p.add_argument("--rung", type=int, default=len(LADDER),
                   help="difficulty-ladder rung to build "
                        f"(default: {len(LADDER)}, the latest)")
    p.add_argument("--verbose", action="store_true",
                   help="print raw model output")
    return p.parse_args()


def main() -> None:
    args = parse_args()
    spec = build_spec(args.rung)

    hdr("SPEC")
    log(f"rung:        {args.rung} of {len(LADDER)}")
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