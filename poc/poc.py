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
import sys
import time
from typing import Any

from llama_cpp import Llama

from ladder import LADDER, build_spec
from llm import load_model
from poc_logging import (
    SEP_FINAL,
    hdr,
    hr,
    log,
    log_error,
)
from poc_types import CaseResult, ResolveTrace, RungResult
from resolve import resolve_all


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
    trace = resolve_all(
        llm, spec,
        temperature=args.temperature,
        max_lines=args.max_lines,
        verbose=args.verbose,
    )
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

    llm = load_model(args.model, args.n_ctx, args.n_gpu_layers, args.temperature)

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