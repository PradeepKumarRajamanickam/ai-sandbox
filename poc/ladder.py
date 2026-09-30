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

Guard policy: scalar steps guard unless the summary contains "Assume".
  - Summary names a fallback value   -> guard, use that value.
  - Summary says "Assume ..."        -> precondition holds on valid inputs;
                                        emit direct form, let invalid inputs
                                        raise (the runner asserts the raise).
  - Neither                          -> guard with type default (0 / 0.0).

Guards are on the denominator (for division) or on the collection being
empty (for aggregates).

Guard / fallback shapes covered:
  - fallback named in prose                 (rungs 4, 5, 6, 7, 10, 11)
  - fallback defaulted: "Neither" branch    (rungs 9, 12)
  - precondition via "Assume", no guard     (rungs 3, 8)
  - guard on denominator                    (rungs 6, 7, 8, 9)
  - guard on collection being empty         (rungs 3, 4, 5, 10, 11, 12)
  - falsy-scalar trap (sum)                 (rung 5)
  - falsy-scalar trap (max, min)            (rungs 10, 11; added
                                              speculatively, both passed
                                              first try — kept as
                                              regression coverage for
                                              operator-agnostic guard)
  - wrong-collection trap                   (rung 7)
  - "Neither" branch, int return            (rung 12; added speculatively,
                                              passed first try — kept as
                                              regression coverage)

Rungs 8 and 9 are twins. Same target, same cases, and the ONLY difference
is one sentence: rung 8 says "Assume nums contains at least one negative
number", rung 9 says nothing. Under the guard policy this yields two
different correct behaviors on the (1, 2, 3) case:
  - rung 8: precondition stated, no guard emitted, ZeroDivisionError raised.
  - rung 9: no precondition stated, guard emitted, 0.0 returned.
The pair tests whether the model reads "Assume" as a no-guard signal.

Rungs 10 and 11 are parallel to rung 5. Rung 5 tests the falsy-scalar trap
on sum(odds); rungs 10 and 11 test it on max and min. For sum, the wrong
form is `sum($0) if sum($0) else -1` (guarding on the wrong name). For
max/min, the wrong form is usually `max($0) or 0` — the `or` idiom, which
collapses falsy-but-valid results (0) into the fallback. Both max/min
rungs passed on first try, so they are kept as regression coverage.

Rung 12 covers the int-typed "Neither" branch (rung 9 is the float one)
and exercises a guard on a bare param (`max(nums) if nums else 0`),
which is a code shape rung 9 doesn't reach because its guard is on $1.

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
    # rung 3 — "Assume" clause, no fallback. No guard on the aggregate.
    # No case violates the precondition; adding one would test the same
    # no-guard branch that rung 8's (1, 2, 3) case already exercises.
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
    # rung 8 — "Assume" clause, no fallback. No guard emitted; precondition
    # violation raises. The (1, 2, 3) case has no negatives, so the
    # denominator is 0 and the division raises ZeroDivisionError — correct
    # behavior under the "Assume" policy.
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
    # rung 9 — twin of rung 8, minus the "Assume ..." sentence. No
    # precondition stated, so the guard is emitted and the (1, 2, 3) case
    # returns the default 0.0 instead of raising. "Neither" branch, float.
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
    # Added speculatively; passed first try. Kept as regression coverage.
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
    # Added speculatively; passed first try. Kept as regression coverage.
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
    # rung 12 — "Neither" branch for an int return. No fallback named, no
    # "Assume" clause, so the policy says: guard with the type default (0
    # for int). Also exercises a guard on a bare param (`nums`), not on a
    # $N intermediate — a code shape rung 9 doesn't reach because its
    # guard is on $1.
    # Added speculatively; if it passes first try, keep as regression.
    # The trap this rung would catch is `max(nums) if nums else -1`
    # (borrowing the fallback value from rungs 10/11 instead of using
    # the type default 0).
    {
        "name": "max_or_zero",
        "descr": "Return the largest number in nums.",
        "params": [
            {"name": "nums", "type": "list[int]",
             "descr": "list of integers"},
        ],
        "return_type": "int",
        "cases": [
            (([3, 1, 4, 1, 5],), 5),
            (([-2, -3, -1],), -1),
            (([],), 0),     # guard fires, type default for int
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