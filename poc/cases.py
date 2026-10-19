from __future__ import annotations

from typing import Any

from poc_logging import log, log_error
from poc_types import CaseResult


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
