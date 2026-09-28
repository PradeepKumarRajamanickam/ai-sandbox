"""
ladder.py — Difficulty-ladder specs for the reverse-resolution codegen POC.

Each rung is a spec dict: name, descr, params, return_type, cases. The rungs
are ordered by which mechanism of the resolve loop they stress next, not by
human-perceived difficulty.

`cases` is a list of (args_tuple, expected_result). The runner in poc.py
execs the assembled function and calls it with each case. An empty `cases`
list means "no automated scoring" — the rung is manual-review only.

Climb one rung at a time; don't skip. If rung N fails, the cause is rung N's
mechanism, not something carried from rung N-1 — that's the whole point.

Guard shapes covered so far:
  - truthiness on a collection    (rungs 3a, 3b)
  - precondition                  (rung 3a)
  - falsy-scalar trap             (rung 5)
  - explicit division-by-zero     (rung 6)

Still untested: deep chain (3–4 levels), name-reuse / type-conflict.

Non-goal: per-expression fallbacks with *different* values in one chain.
Not exercised by any rung; revisit only when a rung forces it.
"""

from __future__ import annotations

from typing import Any


LADDER: list[dict[str, Any]] = [
    # rung 1 — baseline: single step, params-only, no intermediates.
    {
        "name": "add",
        "descr": "Return the sum of two numbers.",
        "params": [
            {"name": "a", "type": "float", "descr": "first number"},
            {"name": "b", "type": "float", "descr": "second number"},
        ],
        "return_type": "float",
        "cases": [
            ((1.0, 2.0), 3.0),
            ((0.0, 0.0), 0.0),
            ((-1.5, 2.5), 1.0),
        ],
    },
    # rung 2 — first real intermediate: pop → declare → push → pop.
    # Precondition: nums contains at least one positive number.
    {
        "name": "average_positive",
        "descr": "Return the average of the positive numbers in nums. "
                 "Assume nums contains at least one positive number.",
        "params": [
            {"name": "nums", "type": "list[float]",
             "descr": "list of numbers"},
        ],
        "return_type": "float",
        "cases": [
            (([1.0, 2.0, 3.0],), 2.0),
            (([-1.0, 1.0, 3.0],), 2.0),
            (([5.0],), 5.0),
        ],
    },
    # rung 3a — precondition, two-step preserved (no fallback in prose).
    {
        "name": "max_even_pre",
        "descr": "Return the largest even number in nums. "
                 "Assume nums contains at least one even number.",
        "params": [
            {"name": "nums", "type": "list[int]",
             "descr": "list of integers"},
        ],
        "return_type": "int",
        "cases": [
            (([2, 4, 6],), 6),
            (([1, 3, 5, 8],), 8),
            (([2],), 2),
        ],
    },
    # rung 3b — fallback named in prose; model inlines the literal.
    # Twin of 3a: run them back to back and watch that 3a stays clean.
    {
        "name": "max_even",
        "descr": "Return the largest even number in nums, or 0 if there "
                 "are none.",
        "params": [
            {"name": "nums", "type": "list[int]",
             "descr": "list of integers"},
        ],
        "return_type": "int",
        "cases": [
            (([2, 4, 6],), 6),
            (([1, 3, 5],), 0),
            (([7, 4, 2, 9],), 4),
            (([],), 0),
        ],
    },
    # rung 4 — falsy-scalar guard trap.
    # The correct decomposition keeps the collection (`odds`) around and
    # guards on it. A wrong decomposition computes sum(odds) first and
    # guards on the sum, which is falsy when the sum is legitimately 0
    # (e.g. nums = [1, -1]) and returns the fallback instead of 0.
    {
        "name": "sum_odds_or_neg_one",
        "descr": "Return the sum of the odd numbers in nums, or -1 if "
                 "there are none.",
        "params": [
            {"name": "nums", "type": "list[int]",
             "descr": "list of integers"},
        ],
        "return_type": "int",
        "cases": [
            (([1, 3, 5],), 9),
            (([2, 4],), -1),
            (([1, -1],), 0),        # the trap: legitimate sum is 0
            (([],), -1),
        ],
    },
    # rung 5 — explicit division-by-zero guard.
    # The failure site is `a / b` when b == 0. The trap is guarding on the
    # wrong variable: `a / b if a else 0.0` looks plausible but raises on
    # (1.0, 0.0). The case `((1.0, 0.0), 0.0)` is the one that catches it.
    # The case `((0.0, 5.0), 0.0)` verifies the correct guard doesn't
    # misfire on a legitimately-zero numerator.
    {
        "name": "safe_divide",
        "descr": "Return a / b, or 0.0 if b is zero.",
        "params": [
            {"name": "a", "type": "float", "descr": "numerator"},
            {"name": "b", "type": "float", "descr": "denominator"},
        ],
        "return_type": "float",
        "cases": [
            ((6.0, 2.0), 3.0),
            ((1.0, 0.0), 0.0),      # the trap
            ((0.0, 5.0), 0.0),      # legit zero numerator
            ((-6.0, 2.0), -3.0),
        ],
    },
]


def build_spec(rung: int | None = None) -> dict[str, Any]:
    """Return the spec for a given rung. None = latest rung."""
    if rung is None:
        rung = len(LADDER)
    if rung < 1 or rung > len(LADDER):
        raise SystemExit(f"--rung must be in 1..{len(LADDER)}")
    return LADDER[rung - 1]