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
  - fallback named in prose                 (rungs 4, 5, 6, 7, 10, 11, 13, 14)
  - fallback defaulted: "Neither" branch    (rungs 9, 12; both passed first
                                              try — kept as regression for
                                              the type-default path)
  - precondition via "Assume", no guard     (rungs 3, 8)
  - guard on denominator                    (rungs 6, 7, 8, 9)
  - guard on collection being empty         (rungs 3, 4, 5, 10, 11, 12)
  - guard on bare param (no $N)             (rung 12)
  - guard on dict-key membership            (rung 13; condition is `k in d`,
                                              not truthiness; failure is
                                              KeyError. Model emitted the
                                              idiomatic `d.get(k, 0)` — all
                                              cases passed, but the explicit
                                              guard shape was not produced,
                                              so the rung does not isolate
                                              the shape it was written for)
  - guard on list index range               (rung 14; no stdlib method
                                              sidesteps it, so it forces an
                                              explicit bound check. The
                                              strict case set — `i=-1` and
                                              `i=-10` both included — forces
                                              the full-range form
                                              `-len(nums) <= i < len(nums)`;
                                              the common wrong guard
                                              `i < len(nums)` passes the
                                              `i=-1` case but raises
                                              IndexError on `i=-10`)
  - falsy-scalar trap (sum)                 (rung 5)
  - falsy-scalar trap (max, min)            (rungs 10, 11; added
                                              speculatively, both passed
                                              first try — kept as
                                              regression coverage for
                                              operator-agnostic guard)
  - falsy-scalar trap (dict value)          (rung 13 case 3: present key
                                              with value 0 must not collapse
                                              into fallback)
  - falsy-scalar trap (list element)        (rung 14 case 6: present index
                                              with value 0 must not collapse
                                              into fallback)
  - wrong-collection trap                   (rung 7)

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
and exercises a guard on a bare param — `max(nums) if nums else 0` — which
is a code shape rung 9 doesn't reach because its guard is on $1. Passed
first try; the type-default path works for int without a named fallback.

Rung 13 introduces a new guard shape: dict-key membership. The condition
is `k in d`, not truthiness; the failure being guarded is KeyError, not
ValueError or ZeroDivisionError. The scalar prompt's rule 7 prose is
operation-agnostic ("guard every operation that could fail on empty or
zero input"), but its two bullets and three examples are all about falsy
guards — so the open question this rung answers is whether the model
generalizes the rule to membership, or pattern-matches on the bullets and
emits a bare `d[k]`. Case 3 (present key, falsy value 0) is the dict
analog of rung 5's trap: `d[k] if k in d else 0` passes it, `d.get(k) or 0`
collapses it into the fallback and fails. `d.get(k, 0)` is accepted as a
pass — semantically identical, different shape, same reasoning as the
comprehension-fusion acceptance.

Rung 14 is the companion to rung 13 and closes the gap rung 13 left open.
Rung 13 was satisfiable by a stdlib call (`dict.get`) that *is* the guard
expressed differently, so it did not force the explicit `in`-condition
shape. List indexing by position has no equivalent escape hatch: there is
no `list.get`, and `try/except` is banned by the prompt, so the model must
produce an explicit bound check. The strict case set is what makes the
rung sharp: including both `i=-1` (valid negative index) and `i=-10`
(out-of-range negative index on a length-3 list) rules out the common
wrong guard `nums[i] if i < len(nums) else 0`, which passes the `i=-1`
case (`-1 < 3` → True → `nums[-1]` → 30, correct by accident) but raises
IndexError on `i=-10` (`-10 < 3` → True → `nums[-10]` → IndexError). Only
the full-range form `-len(nums) <= i < len(nums)` (or the equivalent
two-clause `and`) passes all six cases. Case 6 is the list-flavored falsy
trap: present index, value 0, must return 0, not the fallback.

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
    # for int). Also exercises a guard on a bare param — `max(nums) if
    # nums else 0` — which is a code shape rung 9 doesn't reach because
    # its guard is on $1.
    # Added speculatively; passed first try. Kept as regression coverage.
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
    # rung 13 — dict-key guard. New guard shape: condition is membership
    # (`k in d`), not truthiness; failure guarded is KeyError. Single step,
    # no intermediates — the whole rung is the model's response to rule 7's
    # "every operation that could fail" vs. its falsy-shaped bullets.
    # Case 3 is the dict-flavored falsy trap: present key, value 0, must
    # return 0 (not the fallback). `d[k] if k in d else 0` and `d.get(k, 0)`
    # both pass; `d.get(k) or 0` and bare `d[k]` both fail.
    # Observed: model emitted `d.get(k, 0)`. All cases passed. Explicit
    # guard shape not produced — see rung 14 for the companion rung that
    # has no stdlib escape hatch.
    {
        "name": "lookup_or_zero",
        "descr": "Return the value for key k in d, or 0 if k is not in d.",
        "params": [
            {"name": "d", "type": "dict[str, int]", "descr": "mapping"},
            {"name": "k", "type": "str", "descr": "key to look up"},
        ],
        "return_type": "int",
        "cases": [
            (({"a": 1, "b": 2}, "a"), 1),
            (({"a": 1}, "z"), 0),           # missing key -> fallback
            (({"x": 0}, "x"), 0),           # present key, falsy value
            (({}, "k"), 0),                 # empty dict
        ],
    },
    # rung 14 — list index guard. Companion to rung 13, closing the gap
    # rung 13 left open: list indexing has no stdlib method that sidesteps
    # the explicit guard, and try/except is banned by the prompt, so the
    # model must emit a bound check.
    #
    # The strict case set is load-bearing. Including both i=-1 (valid
    # negative index) and i=-10 (out-of-range on a length-3 list) rules
    # out the common wrong guard `nums[i] if i < len(nums) else 0`:
    #   i=-1: -1 < 3  -> True  -> nums[-1]  -> 30  (passes, by accident)
    #   i=-10: -10 < 3 -> True  -> nums[-10] -> IndexError (fails)
    # Only the full-range form `-len(nums) <= i < len(nums)` (or the
    # equivalent two-clause `and`) passes all six cases.
    #
    # Case 6 is the list-flavored falsy trap: present index, value 0,
    # must return 0, not the fallback.
    {
        "name": "at_index_or_zero",
        "descr": "Return the element at index i in nums, or 0 if i is "
                 "out of range.",
        "params": [
            {"name": "nums", "type": "list[int]",
             "descr": "list of integers"},
            {"name": "i", "type": "int", "descr": "index to read"},
        ],
        "return_type": "int",
        "cases": [
            (([10, 20, 30], 1), 20),       # normal
            (([10, 20, 30], 5), 0),        # too large -> fallback
            (([10, 20, 30], -1), 30),      # negative index, valid
            (([10, 20, 30], -10), 0),      # too negative -> fallback
            (([], 0), 0),                  # empty list
            (([0, 1, 2], 0), 0),           # present index, falsy value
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