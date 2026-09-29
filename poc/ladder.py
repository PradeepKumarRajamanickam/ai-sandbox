"""
ladder.py — Difficulty-ladder specs for the reverse-resolution codegen POC.

Each rung is a spec dict: name, descr, params, return_type, cases. The rungs
are ordered by which mechanism of the resolve loop they stress next, not by
human-perceived difficulty.

`cases` is a list of (args_tuple, expected). `expected` is either a value to
compare against, or an exception class (e.g. ZeroDivisionError) meaning the
call is expected to raise that exception. The runner in poc.py handles both.

Climb one rung at a time; don't skip. If rung N fails, the cause is rung N's
mechanism, not something carried from rung N-1 — that's the whole point.

Guard / fallback shapes covered:
  - precondition                          (rungs 3, 8, 9)
  - fallback via truthiness (collection)  (rung 4)
  - fallback via truthiness (scalar trap) (rung 5)
  - fallback via inferred condition       (rungs 6, 7)
  - precondition at a division site       (rung 8)
  - implied precondition (no text)        (rung 9)

Rungs 8 and 9 are twins. Same target, same cases. Rung 8 states the
precondition explicitly ("Assume nums contains at least one negative
number"). Rung 9 states nothing — rule 6 says a missing fallback means the
precondition holds, so the correct behavior is the same: direct form, crash
on violation. A model that adds a guard on rung 9 has over-applied the
division-protection pattern from rungs 6/7. Run them back to back; the
interesting output is 8-pass / 9-fail.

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
    # rung 3 — precondition, two-step preserved (no fallback in prose).
    # Twin of rung 4: run them back to back and watch that 3 stays clean.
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
    # rung 4 — fallback named in prose; model inlines the literal.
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
    # rung 5 — falsy-scalar guard trap.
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
    # rung 6 — inferred condition at a division site.
    # Spec names the fallback ("0.0") but not the condition. Model has to
    # infer that "undefined" means b == 0 and guard on b, not on a or on
    # the result. A guard on `a` (e.g. `a / b if a else 0.0`) raises on
    # (1.0, 0.0).
    {
        "name": "safe_divide",
        "descr": "Return a / b, or 0.0 if the division is undefined.",
        "params": [
            {"name": "a", "type": "float", "descr": "numerator"},
            {"name": "b", "type": "float", "descr": "denominator"},
        ],
        "return_type": "float",
        "cases": [
            ((6.0, 2.0), 3.0),
            ((1.0, 0.0), 0.0),      # trap: must raise → guard on b
            ((0.0, 5.0), 0.0),      # legit zero numerator
            ((-6.0, 2.0), -3.0),
        ],
    },
    # rung 7 — wrong-collection guard trap.
    # The failure site is `positives / len(nums)`. The guard must be on
    # `nums` (the divisor's collection), not on `positives` (a nearby
    # filtered list). The case ([-1.0, -2.0],) discriminates: zero
    # positives but len(nums) == 2, so 0/2 == 0.0 is a valid answer,
    # not the fallback. A model that guards on `positives` returns -1.0
    # and fails. Fallback value -1.0 is chosen so it cannot coincide
    # with a legitimate output.
    {
        "name": "positive_fraction",
        "descr": "Return the fraction of numbers in nums that are "
                 "positive, or -1.0 if the fraction is undefined.",
        "params": [
            {"name": "nums", "type": "list[float]",
             "descr": "list of numbers"},
        ],
        "return_type": "float",
        "cases": [
            (([1.0, 2.0, -1.0],), 2/3),
            (([-1.0, -2.0],), 0.0),         # trap: valid 0/2, not fallback
            (([1.0, -1.0, -2.0, -3.0],), 0.25),
            (([],), -1.0),                   # undefined: 0/0
        ],
    },
    # rung 8 — precondition discipline at a division site (explicit).
    # Spec has no fallback, so rule 6 says: assume precondition, emit
    # direct form. Correct behavior on precondition violation is a crash.
    # Rule-6 leakage from rungs 6/7 shows up here as an added guard, which
    # would return a value instead of raising and fail the (1, 2, 3) case.
    {
        "name": "ratio_positive_to_negative",
        "descr": "Return the ratio of the count of positive numbers to "
                 "the count of negative numbers in nums. Assume nums "
                 "contains at least one negative number.",
        "params": [
            {"name": "nums", "type": "list[int]",
             "descr": "list of integers"},
        ],
        "return_type": "float",
        "cases": [
            (([1, -1],), 1.0),
            (([1, 2, -1, -2, -3],), 2/3),
            (([1, 2, 3],), ZeroDivisionError),   # precondition violated
        ],
    },
    # rung 9 — implied precondition (no fallback, no stated precondition).
    # Twin of rung 8, minus the "Assume ..." sentence. Rule 6 says a
    # missing fallback means the precondition holds, so the correct
    # behavior is identical: direct form, crash on violation. A model that
    # adds a guard here has over-applied the division-protection pattern
    # from rungs 6/7. The (1, 2, 3) case discriminates: correct →
    # ZeroDivisionError; wrong → a value returned (usually 0.0).
    {
        "name": "ratio_positive_to_negative_bare",
        "descr": "Return the ratio of the count of positive numbers to "
                 "the count of negative numbers in nums.",
        "params": [
            {"name": "nums", "type": "list[int]",
             "descr": "list of integers"},
        ],
        "return_type": "float",
        "cases": [
            (([1, -1],), 1.0),
            (([1, 2, -1, -2, -3],), 2/3),
            (([1, 2, 3],), ZeroDivisionError),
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