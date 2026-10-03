"""
poc.py — Reverse-resolution codegen POC (take 15)

Single-file, plain functions, statically typed.
Resolves a stateless Python function backwards from its return value,
assembles it, syntax-checks it, and runs its declared test cases.

Usage:
    python poc.py --model /path/to/model.gguf                    # latest rung
    python poc.py --model /path/to/model.gguf --rung 2           # specific rung
    python poc.py --model /path/to/model.gguf --rung all         # every rung

Files:
    poc.py     — this file: loop, assembly, case runner, CLI, user prompt
    ladder.py  — difficulty-ladder specs + build_spec()
    prompts.py — SYSTEM_PROMPT_COLLECTION + SYSTEM_PROMPT_SCALAR

Design notes:
  - Two system prompts, routed by target type. Collection targets get
    SYSTEM_PROMPT_COLLECTION (comprehension is the whole expression);
    scalar targets get SYSTEM_PROMPT_SCALAR (one operation per step,
    filtered collections deferred as new_inputs). Routing is decided in
    pick_system_prompt() from the target's declared type.
  - Fallbacks are expressed as inline literals by the model, driven by the
    spec's prose. There is no structured default_return field.
  - Preconditions are the contract: a spec that does not name a fallback is
    assumed to hold on all valid inputs; a runtime crash on a precondition
    violation is correct behavior. A case whose expected value is an
    exception class asserts that the call raises it.
  - The user prompt carries state only: spec, params, target. Behavioral
    instructions live in the system prompt.
  - Cycle guard in resolve_all aborts fast on self-referential steps.
  - --rung all: loads the model once, runs every rung in order, continues
    past failures, prints a summary with per-case results, exits non-zero
    if any rung failed.
  - resolve_all returns a ResolveTrace (pop_order + assembly_order +
    declared_descr). run_one prints the resolved graph in both orders
    before assembly, so a bad resolved_order.reverse() is visible.
"""

from __future__ import annotations

import argparse
import json
import keyword
import re
import sys
import time
from dataclasses import dataclass, field
from typing import Any

from llama_cpp import Llama

from ladder import LADDER, build_spec
from prompts import SYSTEM_PROMPT_COLLECTION, SYSTEM_PROMPT_SCALAR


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
COLLECTION_PREFIXES: tuple[str, ...] = ("list", "set", "tuple", "dict")


# ---------------------------------------------------------------------------
# prompt routing
# ---------------------------------------------------------------------------

def is_collection_type(type_str: str) -> bool:
    """True if type_str names a collection (list[...], set[...], etc.).
    str is excluded — it behaves as a scalar in this POC (indexed, len'd,
    never filtered)."""
    head = type_str.strip().split("[", 1)[0].strip()
    return head in COLLECTION_PREFIXES


def pick_system_prompt(type_str: str) -> str:
    return (SYSTEM_PROMPT_COLLECTION if is_collection_type(type_str)
            else SYSTEM_PROMPT_SCALAR)


# ---------------------------------------------------------------------------
# result records
# ---------------------------------------------------------------------------

@dataclass
class CaseResult:
    args: tuple[Any, ...]
    expected: Any
    passed: bool
    got: Any = None
    exc_name: str | None = None
    exc_msg: str | None = None

    def label(self, fname: str) -> str:
        call = f"{fname}({_fmt_args(self.args)})"
        expects_exc = (isinstance(self.expected, type)
                       and issubclass(self.expected, BaseException))
        if expects_exc:
            if self.passed:
                return f"✓ {call} raised {self.expected.__name__}"
            if self.exc_name:
                return (f"✗ {call} raised {self.exc_name}, "
                        f"expected {self.expected.__name__}")
            return (f"✗ {call} == {self.got!r}, "
                    f"expected raise {self.expected.__name__}")
        if self.exc_name:
            return f"✗ {call} raised {self.exc_name}: {self.exc_msg}"
        if self.passed:
            return f"✓ {call} == {self.expected!r}"
        return f"✗ {call} == {self.got!r}, expected {self.expected!r}"


@dataclass
class RungResult:
    rung: int
    name: str
    ok: bool
    stage: str = "done"
    message: str = ""
    cases: list[CaseResult] = field(default_factory=list)


@dataclass
class ResolveTrace:
    """Result of resolve_all.

    pop_order      — entries in the order they were generated (top of
                     stack first: the return value is entry 0).
    assembly_order — pop_order reversed. Dependencies precede dependents.
    declared_descr — canonical name -> descr, for every name that was
                     either a param or a declared new_input. Used to
                     label deps in the printed graph.
    """
    pop_order: list[dict[str, Any]]
    assembly_order: list[dict[str, Any]]
    declared_descr: dict[str, str]


# ---------------------------------------------------------------------------
# logging helpers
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
             resolved: dict[str, dict[str, Any]],
             prompt_name: str) -> None:
    hr(SEP_STEP[0])
    log(f"[step {n}] resolve '{var['name']}'  type={var['type']}")
    log(f"         descr: {var['descr']}")
    plist = ", ".join(f"{p['name']}: {p['type']}" for p in params) or "(none)"
    log(f"         known params: {plist}")
    rlist = ", ".join(f"{k}: {v['type']}" for k, v in resolved.items()) or "(none)"
    log(f"         resolved so far: {rlist}")
    log(f"         prompt: {prompt_name}")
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
# user prompt (state only)
# ---------------------------------------------------------------------------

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
                ) -> ResolveTrace | None:
    params: list[dict[str, str]] = spec["params"]  # type: ignore[assignment]
    param_names: set[str] = {p["name"] for p in params}
    used_names: set[str] = set(param_names) | {"result"}

    # canonical name -> descr, for params and every declared new_input.
    declared_descr: dict[str, str] = {p["name"]: p["descr"] for p in params}

    stack: list[dict[str, str]] = [{
        "name": "result",
        "type": spec["return_type"],  # type: ignore[assignment]
        "descr": spec["descr"],       # type: ignore[assignment]
    }]
    resolved: dict[str, dict[str, Any]] = {}
    resolved_order: list[dict[str, Any]] = []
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
        system = pick_system_prompt(var["type"])
        prompt_name = ("SYSTEM_PROMPT_COLLECTION"
                       if is_collection_type(var["type"])
                       else "SYSTEM_PROMPT_SCALAR")
        step_hdr(step_n, var, params, resolved, prompt_name)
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
            # Record the descr the model gave this dep, whether or not it
            # ends up being popped (params skip the pop).
            declared_descr.setdefault(canonical, ni["descr"])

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
            "descr": var["descr"],
            "expr": expr,
            "expr_raw": expr_raw,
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

    assembly_order = list(reversed(resolved_order))
    return ResolveTrace(
        pop_order=resolved_order,
        assembly_order=assembly_order,
        declared_descr=declared_descr,
    )


# ---------------------------------------------------------------------------
# graph rendering
# ---------------------------------------------------------------------------

def _render_graph(trace: ResolveTrace, spec_descr: str) -> None:
    hdr("RESOLVED GRAPH")

    log("pop order (as generated):")
    if not trace.pop_order:
        log("  (empty)")
    for i, e in enumerate(trace.pop_order, 1):
        log(f"  {i}. {e['name']:<10} ({e['type']}) = {e['expr_raw']!r}")
        log(f"       descr: {e.get('descr') or spec_descr}")
        if e["deps"]:
            log("       deps:")
            for d in e["deps"]:
                dd = trace.declared_descr.get(d, "(unresolved)")
                log(f"         - {d}: {dd}")
    log("")

    log("assembly order (reversed):")
    if not trace.assembly_order:
        log("  (empty)")
    for i, e in enumerate(trace.assembly_order, 1):
        log(f"  {i}. {e['name']:<10} ({e['type']}) = {e['expr']}")
        log(f"       descr: {e.get('descr') or spec_descr}")
        if e["deps"]:
            log("       deps:")
            for d in e["deps"]:
                dd = trace.declared_descr.get(d, "(unresolved)")
                log(f"         - {d}: {dd}")
    log("")


# ---------------------------------------------------------------------------
# assembly
# ---------------------------------------------------------------------------

def assemble(spec: dict[str, Any],
             resolved_order: list[dict[str, Any]]) -> str:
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
# case runner
# ---------------------------------------------------------------------------

def _eq(got: Any, expected: Any, tol: float = 1e-9) -> bool:
    if isinstance(got, float) and isinstance(expected, float):
        return abs(got - expected) < tol
    return got == expected


def _fmt_args(args: tuple[Any, ...]) -> str:
    return ", ".join(repr(a) for a in args)


def _is_exc_class(x: Any) -> bool:
    return isinstance(x, type) and issubclass(x, BaseException)


def run_cases(code: str, name: str,
              cases: list[tuple[tuple[Any, ...], Any]]
              ) -> list[CaseResult]:
    if not cases:
        return []

    ns: dict[str, Any] = {}
    try:
        exec(code, ns)
    except Exception as e:
        log_error(f"exec failed: {type(e).__name__}: {e}")
        return [CaseResult(args=(), expected=None, passed=False,
                           exc_name=type(e).__name__, exc_msg=str(e))]

    fn = ns.get(name)
    if fn is None:
        log_error(f"function '{name}' not found after exec")
        return [CaseResult(args=(), expected=None, passed=False,
                           exc_name="NameError",
                           exc_msg=f"function '{name}' not found")]

    results: list[CaseResult] = []
    for args, expected in cases:
        expects_exc = _is_exc_class(expected)
        try:
            got = fn(*args)
        except Exception as e:
            passed = expects_exc and isinstance(e, expected)
            cr = CaseResult(args=args, expected=expected, passed=passed,
                            exc_name=type(e).__name__, exc_msg=str(e))
            log(f"  {cr.label(name)}")
            results.append(cr)
            continue
        if expects_exc:
            cr = CaseResult(args=args, expected=expected,
                            passed=False, got=got)
            log(f"  {cr.label(name)}")
            results.append(cr)
            continue
        ok = _eq(got, expected)
        cr = CaseResult(args=args, expected=expected, passed=ok, got=got)
        log(f"  {cr.label(name)}")
        results.append(cr)
    return results


# ---------------------------------------------------------------------------
# run one rung
# ---------------------------------------------------------------------------

def run_one(llm: Llama, rung_n: int, args: argparse.Namespace) -> RungResult:
    spec = build_spec(rung_n)

    hdr(f"RUNG {rung_n}/{len(LADDER)} — {spec['name']}")
    log(f"descr:       {spec['descr']}")
    for p in spec["params"]:  # type: ignore[union-attr]
        log(f"param:       {p['name']}: {p['type']} — {p['descr']}")
    log(f"return_type: {spec['return_type']}")
    log(f"cases:       {len(spec.get('cases', []))}")
    log("")

    t_all = time.perf_counter()
    trace = resolve_all(llm, spec, args)
    resolve_elapsed = time.perf_counter() - t_all

    if trace is None:
        log(f"resolve time: {resolve_elapsed:.2f}s")
        return RungResult(rung=rung_n, name=spec["name"], ok=False,
                          stage="resolve",
                          message="resolve failed (see log above)")

    _render_graph(trace, spec["descr"])
    log(f"resolve time: {resolve_elapsed:.2f}s")
    log("")

    hdr("GENERATED FUNCTION")
    code = assemble(spec, trace.assembly_order)
    log(code)
    log("")

    try:
        compile(code, "<generated>", "exec")
        log("syntax check: OK")
    except SyntaxError as e:
        log(f"syntax check: FAILED — {e}")
        return RungResult(rung=rung_n, name=spec["name"], ok=False,
                          stage="syntax", message=str(e))

    cases = spec.get("cases", [])
    if not cases:
        return RungResult(rung=rung_n, name=spec["name"], ok=True,
                          stage="done")

    hdr("CASES")
    case_results = run_cases(code, spec["name"], cases)
    passed = sum(1 for c in case_results if c.passed)
    total = len(case_results)
    hr(SEP_FINAL[0])
    log(f"cases: {passed}/{total} passed")

    return RungResult(
        rung=rung_n, name=spec["name"], ok=(passed == total),
        stage="cases", cases=case_results,
    )


# ---------------------------------------------------------------------------
# summary rendering
# ---------------------------------------------------------------------------

def _render_rung_block(r: RungResult) -> None:
    mark = "✓" if r.ok else "✗"

    if r.stage == "resolve":
        log(f" {mark} rung {r.rung}: {r.name}  (failed at resolve)")
        return
    if r.stage == "syntax":
        log(f" {mark} rung {r.rung}: {r.name}  (syntax error: {r.message})")
        return

    if not r.cases:
        log(f" {mark} rung {r.rung}: {r.name}  (no cases)")
        return

    log(f" {mark} rung {r.rung}: {r.name}")
    for c in r.cases:
        log(f"  - {c.label(r.name)}")


def render_summary(results: list[RungResult]) -> None:
    hdr("SUMMARY")
    for r in results:
        _render_rung_block(r)


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

def parse_rung_arg(raw: str) -> int | str:
    if raw.strip().lower() == "all":
        return "all"
    try:
        n = int(raw)
    except ValueError:
        raise SystemExit(
            f"--rung must be an integer in 1..{len(LADDER)} or 'all', "
            f"got {raw!r}"
        )
    if n < 1 or n > len(LADDER):
        raise SystemExit(f"--rung must be in 1..{len(LADDER)}, got {n}")
    return n


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Reverse-resolution codegen POC")
    p.add_argument("--model", required=True, help="path to GGUF model file")
    p.add_argument("--n-ctx", type=int, default=2048)
    p.add_argument("--n-gpu-layers", type=int, default=-1)
    p.add_argument("--temperature", type=float, default=0.1)
    p.add_argument("--max-lines", type=int, default=30)
    p.add_argument("--rung", type=str, default=str(len(LADDER)))
    p.add_argument("--verbose", action="store_true")
    return p.parse_args()


def main() -> None:
    args = parse_args()
    rung_arg = parse_rung_arg(args.rung)

    llm = load_model(args)

    if rung_arg == "all":
        hdr(f"LADDER RUN — {len(LADDER)} rungs")
        t_all = time.perf_counter()
        results: list[RungResult] = []
        for n in range(1, len(LADDER) + 1):
            results.append(run_one(llm, n, args))
            log("")
        total_elapsed = time.perf_counter() - t_all

        render_summary(results)
        passed = sum(1 for r in results if r.ok)
        log("")
        log(f"{passed}/{len(results)} rungs passed")
        log(f"total ladder time: {total_elapsed:.2f}s")
        if passed != len(results):
            sys.exit(1)
    else:
        result = run_one(llm, rung_arg, args)
        if not result.ok:
            sys.exit(1)


if __name__ == "__main__":
    main()