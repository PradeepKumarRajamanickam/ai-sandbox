from __future__ import annotations

import time
from typing import TYPE_CHECKING, Any

from assembly import assemble, check_syntax
from cases import run_cases
from graph import render_graph
from ladder import LADDER, build_spec
from poc_logging import hdr, log
from poc_types import RungResult
from report import (
    build_rung_result,
    render_emitted_code,
    render_rung_footer,
    render_rung_header,
)
from resolve import resolve_all

if TYPE_CHECKING:
    from llama_cpp import Llama


def run_one(llm: Llama, rung_n: int, *,
            temperature: float, max_lines: int, verbose: bool) -> RungResult:
    spec = build_spec(rung_n)
    render_rung_header(rung_n, len(LADDER), spec)

    t_all = time.perf_counter()
    trace = resolve_all(
        llm, spec,
        temperature=temperature,
        max_lines=max_lines,
        verbose=verbose,
    )
    resolve_elapsed = time.perf_counter() - t_all

    if trace is None:
        log(f"resolve time: {resolve_elapsed:.2f}s")
        return build_rung_result(
            rung_n, spec["name"], ok=False, stage="resolve",
            message="resolve failed (see log above)",
        )

    render_graph(trace)
    log(f"resolve time: {resolve_elapsed:.2f}s")
    log("")

    code = assemble(spec, trace)
    render_emitted_code(code)

    err = check_syntax(code)
    if err is not None:
        log(f"syntax check: FAILED — {err}")
        return build_rung_result(
            rung_n, spec["name"], ok=False, stage="syntax", message=err,
        )
    log("syntax check: OK")

    cases: list[Any] = spec.get("cases", [])
    if not cases:
        return build_rung_result(rung_n, spec["name"], ok=True, stage="done")

    hdr("CASES")
    case_results = run_cases(code, spec["name"], cases)
    passed = sum(1 for c in case_results if c.passed)
    total = len(case_results)
    render_rung_footer(passed, total)
    return build_rung_result(
        rung_n, spec["name"], ok=(passed == total),
        stage="cases", cases=case_results,
    )


def run_ladder(llm: Llama, *,
               temperature: float, max_lines: int, verbose: bool
               ) -> tuple[list[RungResult], float]:
    hdr(f"LADDER RUN — {len(LADDER)} rungs")
    t_all = time.perf_counter()
    results: list[RungResult] = []
    for n in range(1, len(LADDER) + 1):
        results.append(run_one(
            llm, n,
            temperature=temperature,
            max_lines=max_lines,
            verbose=verbose,
        ))
        log("")
    return results, time.perf_counter() - t_all
