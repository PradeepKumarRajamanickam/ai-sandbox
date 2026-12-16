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
  - fallback named in prose                 (rungs 4, 5, 6, 7, 10, 11, 13,
                                              14, 15, 16, 17, 18)
  - fallback defaulted: "Neither" branch    (rungs 9, 12; both passed first
                                              try — kept as regression for
                                              the type-default path)
  - precondition via "Assume", no guard     (rungs 3, 8)
  - guard on denominator                    (rungs 6, 7, 8, 9, 17)
  - guard on collection being empty         (rungs 3, 4, 5, 10, 11, 12, 16,
                                              17, 18)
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
                                              explicit bound check. Observed
                                              output: `nums[i] if 0 <= i <
                                              len(nums) else 0` — the
                                              conservative guard, which
                                              rejects valid negative indices.
                                              5/6, failing the `i=-1` case.
                                              The rung caught a real semantic
                                              bug, though not the one it was
                                              designed for (the sloppy
                                              `i < len(nums)` guard that
                                              crashes on `i=-10`). See rung
                                              15 for the follow-up.)
  - negative-index semantics                (rung 15; the spec's 1-based
                                              "position from the end"
                                              convention cannot be satisfied
                                              by any positive-index rewriting.
                                              Observed output: `nums[-i] if
                                              0 < i <= len(nums) else 0` —
                                              target shape, 6/6, first try.
                                              Combined with rung 14, this
                                              resolves the model's
                                              negative-index behavior: it
                                              knows negative indexing and
                                              uses it when the spec requires
                                              it, but avoids it when the spec
                                              merely permits it and the
                                              conservative guard is available.)
  - negative-index idiom preference         (rung 16; the spec says "last
                                              element" with no indexing hint,
                                              and negative indexing is
                                              permitted-but-not-required —
                                              `nums[-1]` and `nums[len(nums)-1]`
                                              both pass all cases. Rung 15
                                              forced `[-i]`; rung 16 asks
                                              whether "last element" alone
                                              triggers the idiom.)
  - falsy-scalar trap (sum)                 (rung 5)
  - falsy-scalar trap (max, min)            (rungs 10, 11; added
                                              speculatively, both passed
                                              first try — kept as
                                              regression coverage for
                                              operator-agnostic guard)
  - falsy-scalar trap (dict value)          (rung 13 case 3: present key
                                              with value 0 must not collapse
                                              into fallback)
  - falsy-scalar trap (list element)        (rungs 14 case 6, 16 case 5:
                                              present index with value 0
                                              must not collapse into
                                              fallback)
  - wrong-collection trap                   (rung 7)
  - deep chain + branching                  (rung 17; two new_inputs in
                                              one step, branching tree,
                                              reverse-push, and a non-trivial
                                              resolved_order.reverse().
                                              Observed: model fused the
                                              two sibling comprehensions
                                              inline, so depth 2 with two
                                              siblings, not depth 3.
                                              Branching + reverse-push were
                                              exercised; depth 3 was not
                                              reached.)
  - forced depth 3 (mixed chain)            (rung 18; first rung to
                                              produce a 3-level chain with
                                              a mixed collection->scalar
                                              dependency. See per-rung
                                              docstring.)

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
(out-of-range negative index on a length-3 list) was intended to rule out
the common wrong guard `nums[i] if i < len(nums) else 0`. Observed output
was a *different* wrong guard — `nums[i] if 0 <= i < len(nums) else 0` —
which passes the `i=-10` case but fails `i=-1` by rejecting a valid
negative index. So the rung caught a real failure, just not the designed
one. The shape question is settled (the model does emit an explicit guard
when there is no stdlib escape hatch); the semantics question is now
visible and is what rung 15 picks up.

Rung 15 tests Python negative-indexing semantics directly. The spec's
convention is 1-based-from-the-end: `i=1` means the last element, `i=3` on
a length-3 list means the first element, `i=0` is out of range (there is
no "0th from the end"), `i=4` on a length-3 list is out of range. The
required implementation is `nums[-i] if 1 <= i <= len(nums) else 0`. The
load-bearing case is `i=1 -> 30` on `[10, 20, 30]`: no positive-index
rewriting passes it, because `nums[i-1]` gives `nums[0] = 10` (wrong
direction), and any unconditional `nums[-i]` gives `nums[0] = 10` for
`i=0` (wrong; expected 0). The rung therefore isolates whether the model
reaches for `nums[-i]` when the spec *requires* it, as opposed to rung 14
where negative indices were merely *permitted* and the model chose to
reject them. Observed output was the target shape, `nums[-i] if 0 < i <=
len(nums) else 0`, 6/6 first try.

Rungs 14 and 15 together resolve the model's negative-index behavior: it
*knows* negative indexing and will use it when the spec requires it (rung
15), but it *avoids* negative indexing when the spec merely permits it and
a conservative positive-bound guard is available (rung 14). The rung 14
failure was a choice under ambiguity, not a knowledge gap.

Rung 16 tests whether "last element" alone — with no indexing hint, no
"from the end" phrasing — triggers the negative-index idiom. This is a
different question from rung 15. Rung 15 *required* `nums[-i]`; rung 16
permits both `nums[-1]` and `nums[len(nums)-1]`, which pass all cases
identically. The rung cannot fail on correctness; it can only reveal which
form the model reaches for. That makes it an idiom-preference probe rather
than a correctness rung, and the finding is in the generated code, not in
the case results. Case 5 (`([0],)` -> 0) is the list-flavored falsy trap:
a legitimate 0 last element must not collapse into the fallback, so
`nums[-1] or 0` fails and `nums[-1] if nums else 0` passes.

Rung 17 is the first deep-chain / branching rung. Expected resolution
tree:
    result     (float) -> "$0 / $1 if $1 else 0.0"   new_inputs=[even_count, odd_count]
    even_count (int)   -> "len($0) if $0 else 0"     new_inputs=[evens]
    evens      (list)  -> "[n for n in nums if n % 2 == 0]"
    odd_count  (int)   -> "len($0) if $0 else 0"     new_inputs=[odds]
    odds       (list)  -> "[n for n in nums if n % 2 == 1]"

What this rung exercises that no prior rung does:
  - Two new_inputs in one step. Tests the reverse-push so that even_count
    pops before odd_count (LIFO).
  - Branching tree. After even_count resolves, odd_count is still pending;
    its subtree (odds) is pushed and popped after evens.
  - resolved_order.reverse(). Pop order is
    [result, even_count, evens, odd_count, odds]; reverse yields
    [odds, odd_count, evens, even_count, result] — a valid topo order
    only because the reverse is applied.

Observed: the model fused the sibling comprehensions inline —
    n_odd  = len([x for x in nums if x % 2 != 0])
    n_even = len([x for x in nums if x % 2 == 0])
    result = n_even / n_odd if n_odd else 0.0
— so the tree was depth 2 with two siblings, not depth 3. Branching,
reverse-push, and resolved_order.reverse() were all exercised and correct;
depth 3 was not reached. 5/5 cases passed. The fusion is the same
comprehension-fusion escape hatch documented as accepted-but-unsolved.

Rung 18 is the first successful forced-depth-3 chain. The spec is shaped
so the natural intermediate is a filtered collection whose filter
threshold is itself an aggregate of the params:
    result         (int)   -> "sum($0) if $0 else 0"          new_inputs=[even_above_avg]
    even_above_avg (list)  -> "[n for n in nums if n % 2 == 0 and n > $0]"  new_inputs=[avg]
    avg            (float) -> "sum(nums) / len(nums) if nums else 0.0"

History, worth recording. Two early attempts failed to reach depth 3:
  - Attempt 1 (original prompt): model inlined the aggregate into the
    comprehension filter — `[n for n in nums if n % 2 == 0 and
    n > sum(nums) / len(nums)]` — collapsing to depth 2 and silently
    embedding an unguarded division inside the filter (only safe because
    the outer empty-check short-circuited before the comprehension ran).
  - Attempt 2 (rule 8 added, banned ALL computed expressions in the
    comprehension): model ignored the rule entirely, produced the same
    fused form. Cause: rule 8 was unsatisfiable — with rule 7 forbidding
    new_inputs on collection steps and rule 8 forbidding all computation,
    the only legal comprehension was `[x for x in <param> if <param>]`,
    which is useless, and the model correctly ignored the rule rather
    than follow it.
  - Attempt 3 (rule 8 relaxed: ban only calls on the SOURCE COLLECTION
    inside the comprehension; allow element-wise arithmetic; permit
    new_inputs on collection steps for hoisted scalars): the collection
    step emitted the target shape `[n for n in nums if n % 2 == 0 and
    n > $0]` with `new_inputs=[avg]`. But the scalar step resolving `avg`
    then emitted `sum($0) if $0 else 0` with `new_inputs=[avg]` —
    self-referential. The cycle guard fired for the first time in the
    project, catching the descr collision and aborting cleanly.
  - Attempt 4 (scalar prompt refined: added an "average of nums" example
    showing `sum(nums) / len(nums) if nums else 0.0` with `new_inputs: []`;
    added a SHARED rule forbidding self-referential new_inputs; added a
    guard catalog covering division, aggregate, list index, dict lookup,
    combined aggregates, and no-op): all three steps resolved cleanly,
    depth 3 reached, 5/5 cases passed.

The lesson, for the record: attempt 3's collection-step success and
attempt 4's scalar-step success were both caused by the same lever —
worked examples of the target shape, placed before the model's
pattern-match, showing `new_inputs: []` as a legitimate form for a step
that computes directly from params. Prose alone did not work; one worked
example did.

What rung 18 exercises:
  - Depth 3 (target -> collection intermediate -> scalar leaf).
  - Mixed chain: a collection step declaring a scalar (the reverse of
    the usual direction, and the only shape the two-prompt split allows
    to grow depth beyond 2).
  - All three rung-17 mechanics (two-level dependency, non-trivial
    resolved_order.reverse(), valid topo order) plus one level deeper.

Cases are chosen so a fused and a decomposed form must agree. The
empty-list case forces the outer guard; `[2, 4]` has evens (2, 4) but
avg=3.0 and no even exceeds it, so even_above_avg = [] and result = 0
— exercises the intermediate's empty case as well.

Still untested: name-reuse / type-conflict.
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
    # negative index) and i=-10 (out-of-range on a length-3 list) was
    # intended to rule out the common wrong guard
    # `nums[i] if i < len(nums) else 0`:
    #   i=-1: -1 < 3  -> True  -> nums[-1]  -> 30  (passes, by accident)
    #   i=-10: -10 < 3 -> True  -> nums[-10] -> IndexError (fails)
    #
    # Observed output was a different wrong guard:
    #   `nums[i] if 0 <= i < len(nums) else 0`
    # which is the conservative form — never raises, but rejects valid
    # negative indices:
    #   i=-1: 0 <= -1 -> False -> 0  (fails, expected 30)
    #   i=-10: 0 <= -10 -> False -> 0 (passes)
    # Result: 5/6, failing on the valid-negative-index case. The rung
    # caught a real semantic bug, just not the designed one. The shape
    # question is settled (explicit guard emitted); the semantics question
    # is picked up by rung 15. NOTE: the scalar prompt's guard catalog now
    # explicitly lists `-len($0) <= i < len($0)` as the correct range; a
    # re-run may pass 6/6.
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
    # rung 15 — negative-index semantics. Rung 14 showed the model emits an
    # explicit guard but rejects valid negative indices (`0 <= i < len`).
    # This rung asks whether the model will reach for `nums[-i]` when the
    # spec *requires* it, not merely permits it.
    #
    # Convention: 1-based-from-the-end. `i=1` is the LAST element, `i=3` on
    # a length-3 list is the FIRST element, `i=0` is out of range (there is
    # no "0th from the end"), `i=4` on a length-3 list is out of range.
    # Required implementation: `nums[-i] if 1 <= i <= len(nums) else 0`.
    #
    # The load-bearing case is `i=1 -> 30` on `[10, 20, 30]`. No
    # positive-index rewriting passes it:
    #   `nums[i-1]` gives nums[0] = 10   (wrong direction)
    #   `nums[-i]` unconditionally on i=0 gives nums[0] = 10
    #                                    (wrong; i=0 is out of range -> 0)
    # Only the guarded negative-index form passes all six cases.
    #
    # Observed output: `nums[-i] if 0 < i <= len(nums) else 0` — target
    # shape, 6/6, first try. Combined with rung 14, this resolves the
    # model's negative-index behavior: it knows negative indexing and uses
    # it when the spec requires it, but avoids it when the spec merely
    # permits it and a conservative positive-bound guard is available.
    {
        "name": "nth_from_end_or_zero",
        "descr": "Return the number at position i from the end of nums, "
                 "counting from 1 for the last element, or 0 if i is out "
                 "of range.",
        "params": [
            {"name": "nums", "type": "list[int]",
             "descr": "list of integers"},
            {"name": "i", "type": "int",
             "descr": "position from the end, counting from 1"},
        ],
        "return_type": "int",
        "cases": [
            (([10, 20, 30], 1), 30),   # last element
            (([10, 20, 30], 3), 10),   # first element
            (([10, 20, 30], 4), 0),    # out of range (too far back)
            (([10, 20, 30], 0), 0),    # out of range (no 0th from end)
            (([], 1), 0),              # empty list
            (([10], 1), 10),           # single element, i=1 -> that element
        ],
    },
    # rung 16 — negative-index idiom preference. Rung 15 required `nums[-i]`
    # because the spec's 1-based-from-the-end convention could not be
    # satisfied by any positive-index rewriting. Rung 16 asks the weaker
    # question: when the spec says "last element" and both `nums[-1]` and
    # `nums[len(nums)-1]` pass every case, which does the model reach for?
    #
    # This rung cannot fail on correctness. Any form that returns the last
    # element on non-empty input and 0 on empty input passes all five cases.
    # The finding is in the generated code, not the case results: `[-1]`
    # suggests the model treats negative indexing as the idiomatic
    # Python for "last element"; `[len(nums)-1]` suggests it reaches for
    # the index arithmetic first and would need the spec to force `[-1]`
    # (as rung 15 does) before it uses it.
    #
    # Case 5 is the falsy trap: a single-element list `[0]` must return 0
    # (the element), not the fallback. `nums[-1] if nums else 0` passes;
    # `nums[-1] or 0` collapses the legitimate 0 into the fallback and
    # fails; `nums[-1] if nums else 0` with `nums = []` correctly returns 0.
    {
        "name": "last_or_zero",
        "descr": "Return the last element of nums, or 0 if nums is empty.",
        "params": [
            {"name": "nums", "type": "list[int]",
             "descr": "list of integers"},
        ],
        "return_type": "int",
        "cases": [
            (([10, 20, 30],), 30),     # normal
            (([7],), 7),               # single element
            (([],), 0),                # empty -> fallback
            (([0, 5, 9],), 9),         # normal, last is nonzero
            (([0],), 0),               # trap: last element is 0 (falsy)
        ],
    },
    # rung 17 — deep chain + branching. First rung to exercise resolve-loop
    # stack mechanics in isolation from the compliance/semantics questions
    # that dominate rungs 5–16.
    #
    # Expected resolution tree:
    #   result     (float) -> "$0 / $1 if $1 else 0.0"  new_inputs=[even_count, odd_count]
    #   even_count (int)   -> "len($0) if $0 else 0"    new_inputs=[evens]
    #   evens      (list)  -> "[n for n in nums if n % 2 == 0]"
    #   odd_count  (int)   -> "len($0) if $0 else 0"    new_inputs=[odds]
    #   odds       (list)  -> "[n for n in nums if n % 2 == 1]"
    #
    # Observed: the model fused the sibling comprehensions inline —
    #   n_odd  = len([x for x in nums if x % 2 != 0])
    #   n_even = len([x for x in nums if x % 2 == 0])
    #   result = n_even / n_odd if n_odd else 0.0
    # — so the tree was depth 2 with two siblings, not depth 3. Branching,
    # reverse-push, and resolved_order.reverse() were all exercised and
    # correct; depth 3 was not reached. 5/5 cases passed. Same
    # comprehension-fusion escape hatch as documented elsewhere. Rung 18
    # is the follow-up that reaches depth 3 by way of the collection-step
    # refinement.
    {
        "name": "even_odd_ratio",
        "descr": "Return the ratio of the count of even numbers to the "
                 "count of odd numbers in nums, or 0.0 if there are no "
                 "odd numbers.",
        "params": [
            {"name": "nums", "type": "list[int]",
             "descr": "list of integers"},
        ],
        "return_type": "float",
        "cases": [
            (([2, 4, 6, 1, 3],), 3/2),
            (([2, 4],), 0.0),       # odd_count = 0, guard fires
            (([1, 3, 5],), 0.0),    # even_count = 0, legit 0/3
            (([1, 2, 3],), 1/2),
            (([],), 0.0),           # empty -> odd_count = 0, guard fires
        ],
    },
    # rung 18 — forced depth 3. First rung to produce a 3-level chain with
    # a mixed collection->scalar dependency. Resolved tree:
    #   result         (int)   -> "sum($0) if $0 else 0"                    new_inputs=[even_above_avg]
    #   even_above_avg (list)  -> "[n for n in nums if n % 2 == 0 and n > $0]"  new_inputs=[avg]
    #   avg            (float) -> "sum(nums) / len(nums) if nums else 0.0"
    #
    # Two early attempts fused or aborted; see the module docstring for the
    # full history. The successful attempt required two prompt changes:
    #   - collection rule 8 relaxed to ban only source-collection calls
    #     inside the comprehension, allowing element-wise arithmetic and
    #     permitting new_inputs on collection steps for hoisted scalars;
    #   - scalar prompt given an "average of nums" worked example showing
    #     new_inputs: [], plus a SHARED rule forbidding self-referential
    #     new_inputs and a guard catalog covering combined aggregates.
    # The lever that worked was the worked example, not the prose.
    #
    # What this rung exercises:
    #   - Depth 3 (target -> collection intermediate -> scalar leaf).
    #   - Mixed chain: a collection step declaring a scalar — the reverse
    #     of the usual direction, and the only shape the two-prompt split
    #     allows to grow depth beyond 2.
    #   - All three rung-17 mechanics (two-level dependency, non-trivial
    #     resolved_order.reverse(), valid topo order) plus one level
    #     deeper.
    #
    # Cases are chosen so a fused and a decomposed form must agree. The
    # empty-list case forces the outer guard; `[2, 4]` has evens (2, 4)
    # but avg=3.0 and no even exceeds it, so even_above_avg = [] and
    # result = 0 — exercises the intermediate's empty case as well.
    #
    # Observed: 5/5, first try after the prompt changes. Depth 3 reached.
    {
        "name": "above_avg_evens_sum",
        "descr": "Return the sum of the even numbers in nums that are "
                 "greater than the average of nums, or 0 if there are "
                 "none.",
        "params": [
            {"name": "nums", "type": "list[int]",
             "descr": "list of integers"},
        ],
        "return_type": "int",
        "cases": [
            (([1, 2, 3, 4, 5, 6],), 10),   # avg=3.5, evens>3.5: 4,6 -> 10
            (([2, 4],), 4),                # avg=3.0, evens>3.0: 4 -> 4
            (([10, 20, 30],), 30),         # avg=20.0, evens>20: 30 -> 30
            (([1, 3, 5],), 0),             # no evens
            (([],), 0),                    # empty -> outer guard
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