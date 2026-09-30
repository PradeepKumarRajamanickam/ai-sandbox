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

Guard policy: scalar steps ALWAYS guard. When the spec names a fallback
value, that value is used. When the spec names no fallback, a neutral
default is used: 0 for int return, 0.0 for float. Guards are on the
denominator (for division) or on the collection being empty (for
aggregates). No rung expects a ZeroDivisionError anymore — the guard
prevents it.

Guard / fallback shapes covered:
  - fallback named in prose                 (rungs 4, 5, 6, 7, 10, 11)
  - fallback defaulted (spec names none)    (rungs 3, 8, 9)
  - guard on denominator                    (rungs 6, 7, 8, 9)
  - guard on collection being empty         (rungs 3, 4, 5, 10, 11)
  - falsy-scalar trap (sum)                 (rung 5)
  - falsy-scalar trap (max, min)            (rungs 10, 11)
  - wrong-collection trap                   (rung 7)

Rungs 8 and 9 are twins. Same target, same cases. Rung 8 has an explicit
"Assume ..." sentence; rung 9 has nothing. Under the always-guard policy
the two produce the same shape.

Rungs 10 and 11 are parallel to rung 5. Rung 5 tests the falsy-scalar trap
on sum(odds); rungs 10 and 11 test it on max and min. The traps differ in
what wrong form the model is likeliest to reach for. For sum, the wrong
form is `sum($0) if sum($0) else -1` (guarding on the wrong name). For
max/min, the wrong form is usually `max($0) or 0` — the `or` idiom, which
collapses falsy-but-valid results (0, 0.0, negative zero) into the
fallback. The discriminating cases are the ones where the true result is
falsy.

Still untested: deep chain (3–4 levels), name-reuse / type-conflict,
str-indexing guard, dict-key guard.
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
    # rung 3 — no fallback named in prose; always-guard supplies default.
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
    # rung 5 — falsy-scalar guard trap, on sum(odds).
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
            ((1.0, 0.0), 0.0),      # guard on b, not on a
            ((0.0, 5.0), 0.0),      # legit zero numerator
            ((-6.0, 2.0), -3.0),
        ],
    },
    # rung 7 — wrong-collection guard trap.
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
    # rung 8 — division guard, spec names no fallback.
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
            (([1, 2, 3],), 0.0),                 # guard fires: no negatives
        ],
    },
    # rung 9 — twin of rung 8, minus the "Assume ..." sentence.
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
            (([1, 2, 3],), 0.0),                 # guard fires: no negatives
        ],
    },
    # rung 10 — falsy-scalar trap, on max.
    # Parallel to rung 5 but with `max` instead of `sum`. The correct
    # guard is `max($0) if $0 else -1` — on the collection. Wrong forms:
    #   `max($0) or -1`              — collides on max=0
    #   `max($0) if max($0) else -1` — same collision
    # The discriminating case is ([0, -1, -2],): the true max is 0, which
    # is falsy, so `or` and the nested-guard forms return -1 instead of 0.
    {
        "name": "max_or_neg_one",
        "descr": "Return the largest number in nums, or -1 if nums "
                 "is empty.",
        "params": [
            {"name": "nums", "type": "list[int]",
             "descr": "list of integers"},
        ],
        "return_type": "int",
        "cases": [
            (([3, 1, 4, 1, 5],), 5),
            (([-2, -3, -1],), -1),
            (([0, -1, -2],), 0),     # trap: max is 0 (falsy)
            (([],), -1),
        ],
    },
    # rung 11 — falsy-scalar trap, on min.
    # Same shape as rung 10, `min` instead of `max`. The additional wrong
    # form here is the reverse of rung 10's: `min($0) or -1` collides on
    # min=0, and `min($0) if $0 else -1` is correct. The discriminating
    # case is ([0, 1, 2],): the true min is 0, falsy.
    {
        "name": "min_or_neg_one",
        "descr": "Return the smallest number in nums, or -1 if nums "
                 "is empty.",
        "params": [
            {"name": "nums", "type": "list[int]",
             "descr": "list of integers"},
        ],
        "return_type": "int",
        "cases": [
            (([3, 1, 4, 1, 5],), 1),
            (([-2, -3, -1],), -3),
            (([0, 1, 2],), 0),       # trap: min is 0 (falsy)
            (([],), -1),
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