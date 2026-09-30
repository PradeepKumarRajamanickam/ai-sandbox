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
  - fallback named in prose                 (rungs 4, 5, 6, 7)
  - fallback defaulted (spec names none)    (rungs 3, 8, 9)
  - guard on denominator                    (rungs 6, 7, 8, 9)
  - guard on collection being empty         (rungs 3, 4, 5)
  - falsy-scalar trap                       (rung 5)
  - wrong-collection trap                   (rung 7)

Rungs 8 and 9 are still twins. Same target, same cases. Rung 8 has an
explicit "Assume ..." sentence; rung 9 has nothing. Under the always-guard
policy the two produce the same shape — this pair now tests whether the
model consistently emits the default fallback (0.0) rather than only when
told.

Still untested: deep chain (3–4 levels), name-reuse / type-conflict.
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
    # Precondition: nums contains at least one positive number. Under
    # always-guard, the division step is `$0 / $1 if $1 else 0.0`, but no
    # case violates the precondition, so the guard never fires.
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
    # rung 3 — no fallback named in prose. Under always-guard, the default
    # fallback for an int return is 0, so the emitted shape is
    # `max($0) if $0 else 0`. All cases supply at least one even number,
    # so the guard never fires here — but the shape is now identical to
    # rung 4's, which tests the same emission.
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
            ((1.0, 0.0), 0.0),      # trap: must guard on b, not on a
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
    # and fails.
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
    # Under always-guard, the default fallback for float is 0.0. The
    # (1, 2, 3) case exercises the guard: no negatives → denominator 0 →
    # return 0.0. Previously this case expected ZeroDivisionError under
    # the "precondition holds" contract; that contract is retired.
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
    # rung 9 — twin of rung 8, minus the "Assume ..." sentence. Under
    # always-guard, the emission should be identical to rung 8: default
    # fallback 0.0 on the division. The (1, 2, 3) case exercises it.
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
]


def build_spec(rung: int | None = None) -> dict[str, Any]:
    """Return the spec for a given rung. None = latest rung."""
    if rung is None:
        rung = len(LADDER)
    if rung < 1 or rung > len(LADDER):
        raise SystemExit(f"--rung must be in 1..{len(LADDER)}")
    return LADDER[rung - 1]