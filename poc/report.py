from __future__ import annotations

from typing import Any

from poc_logging import SEP_FINAL, hdr, hr, log
from poc_types import CaseResult, RungResult


def render_rung_header(rung_n: int, n_rungs: int, spec: dict[str, Any]) -> None:
    hdr(f"RUNG {rung_n}/{n_rungs} — {spec['name']}")
    log(f"descr:       {spec['descr']}")
    for p in spec["params"]:  # type: ignore[union-attr]
        log(f"param:       {p['name']}: {p['type']} — {p['descr']}")
    log(f"return_type: {spec['return_type']}")
    log(f"cases:       {len(spec.get('cases', []))}")
    log("")


def render_emitted_code(code: str) -> None:
    hdr("GENERATED FUNCTION")
    log(code)
    log("")


def render_rung_footer(passed: int, total: int) -> None:
    hr(SEP_FINAL[0])
    log(f"cases: {passed}/{total} passed")


def build_rung_result(rung: int, name: str, *, ok: bool, stage: str = "done",
                      message: str = "",
                      cases: list[CaseResult] | None = None) -> RungResult:
    return RungResult(
        rung=rung, name=name, ok=ok, stage=stage, message=message,
        cases=list(cases) if cases is not None else [],
    )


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
