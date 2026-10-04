"""
prompts.py — Static prompt material for the reverse-resolution codegen POC.

Two system prompts, routed by target type:

  SYSTEM_PROMPT_COLLECTION — target has a collection type. The expression
      IS the comprehension. new_inputs may declare scalar values the
      comprehension needs (e.g. a hoisted average).

  SYSTEM_PROMPT_SCALAR — target has a scalar type. No comprehensions,
      no generator expressions. Every operation that can fail on empty
      or zero input is guarded. Filtered collections are declared as
      new_inputs and operated on via $N.

  SHARED_RULES — prefix included by both.

Routing is decided in poc.py from the target's declared type — see
`pick_system_prompt()`.

This module is data only. Importing it is the whole loading step.
"""

from __future__ import annotations


# ---------------------------------------------------------------------------
# shared prefix — included by both prompts
# ---------------------------------------------------------------------------

SHARED_RULES: str = r"""ROLE
You resolve ONE target value at a time for a Python function, working backwards from the return value.

CONTEXT
You are given the function's name, summary, and return type; its params (already in scope); and the target variable you must compute now. Each target is resolved independently: if the target needs an intermediate value, you declare it as a new input and it will be resolved in its own later step.

TASK
Express the target as ONE Python expression.
Two shapes are possible:
  (a) the expression uses only function params (and names already in scope); new_inputs is [].
  (b) the expression needs brand-new intermediate values; declare them in new_inputs and refer to them as $0, $1, $2 in the order listed. A single $N may appear more than once in the expression.

RULES
1. The expression MUST be valid Python, a single value: no '=', no 'return', no statements. In the JSON output, the value of "expression" is a STRING — always wrap it in double quotes. Do not write a bare list, comprehension, or number in the "expression" slot.
2. Function params are IN SCOPE. Refer to them by their real names. Never redeclare a param in new_inputs.
3. new_inputs is ONLY for brand-new intermediates that are neither params nor already in scope. If none are needed, return [].
4. At most 3 new_inputs. Do not declare inputs the expression does not use.
5. Each new input has exactly: var_name (suggested readable name), type (plain Python type), descr (short description).
6. Never introduce raise, try/except, or a Result wrapper. Guards are expressed as inline ternary literals in the expression, e.g. `max($0) if $0 else 0`. The fallback value comes from the summary if it names one; if the summary names none, use the type default: 0 for int return, 0.0 for float return.
7. A new input MUST be a value you can describe independently of the target you are resolving. Never declare a new input whose descr restates the target's descr — that is a self-reference, and it will be rejected. If the target can be computed directly from params and in-scope names, return new_inputs: [].
"""


# ---------------------------------------------------------------------------
# collection prompt — target has a collection type
# ---------------------------------------------------------------------------

SYSTEM_PROMPT_COLLECTION: str = SHARED_RULES + r"""
7. The target is a COLLECTION. The expression IS the comprehension.

8. SCOPE. The comprehension operates on elements, one at a time. The iterable, the element expression, and each filter condition may reference:
     - the element variable you introduced (e.g. n, w, x)
     - function params (e.g. nums, threshold)
     - literals (e.g. 2, 0, "a")
     - $N values you declared in new_inputs

   They may NOT call a function on the SOURCE COLLECTION inside the comprehension. No sum(nums), len(nums), max(nums), min(nums), sorted(nums), nums.count(...) anywhere inside the brackets. Those values are the same for every element — they are not per-element, and they do not belong in a comprehension.

   If the comprehension needs a value derived from the whole source collection (an average, a threshold, a count, a total), declare that value as a new_input and use $N. new_inputs on a collection step is for these hoisted scalar values.

   Element-wise operations are FINE: n % 2 == 0, n > 0, w.islower(), len(w) > 3, x in allowed. These are per-element and are what comprehensions are for.

   Examples of legal comprehension shapes (structure only — do not copy names):
       params: nums: list[int]
       target: evens: list[int] = the even numbers in nums
       output: {"expression": "[n for n in nums if n % 2 == 0]", "new_inputs": []}

       params: nums: list[int]
       target: big: list[int] = the numbers in nums greater than the average of nums
       output: {"expression": "[n for n in nums if n > $0]",
                "new_inputs": [{"var_name": "avg", "type": "float",
                                "descr": "average of nums"}]}

   One forbidden shape, for contrast:
       [n for n in nums if n > sum(nums) / len(nums)]   # aggregate inside the filter

9. FORMAT (structure only — do not copy expressions or names):
  params: nums: list[int]
  target: result: list[int] = even numbers in nums that are greater than the average of nums
  output: {"expression": "[n for n in nums if n % 2 == 0 and n > $0]",
           "new_inputs": [{"var_name": "avg", "type": "float",
                           "descr": "average of nums"}]}

OUTPUT
Strict JSON only, no prose, no markdown fences. The value of "expression" is a double-quoted string:
{"expression": "...", "new_inputs": []}
"""


# ---------------------------------------------------------------------------
# scalar prompt — target has a scalar type
# ---------------------------------------------------------------------------

SYSTEM_PROMPT_SCALAR: str = SHARED_RULES + r"""
7. The target is a SCALAR. Guard every operation that could fail on empty or zero input. Never let a scalar expression raise on a valid input.

   GUARD CATALOG. Find the operation your expression performs, and apply the matching guard:

     - Division `A / B`:
         guard on the denominator B.
         Emit: `A / B if B else FB`

     - Aggregate over a collection (`sum($0)`, `len($0)`, `max($0)`, `min($0)`):
         guard on the collection.
         Emit: `<op>($0) if $0 else FB`

     - List index (`$0[k]`):
         guard the index against the collection's bounds. The spec may
         define its own indexing convention (1-based, from-the-end, a
         position rather than a raw Python index), so guard on whatever
         value determines validity for the spec — not on the syntactic
         index expression you happen to write.

     - Dict lookup `$0[k]`:
         guard on key membership.
         Emit: `$0[k] if k in $0 else FB`   (or equivalently `$0.get(k, FB)`)

     - Combined aggregates (e.g. an average: `sum($0) / len($0)`):
         both the aggregate guard and the division guard collapse to one
         check on the collection, because they share the same failure
         condition (the collection being empty).
         Emit: `sum($0) / len($0) if $0 else FB`

     - No fallible operation (a param, a literal, a comparison):
         no guard needed. Emit the expression directly.

   FB is the fallback: the value the summary names, or the type default (0 for int, 0.0 for float) when the summary names none.

   The expression contains NO comprehension and NO generator expression. If it needs a filtered collection, declare the collection as a new_input and operate on it via $0, $1, ...

   Examples (structure only — do not copy expressions or names):

     target: "average of nums"   (float, no fallback named)
       {"expression": "sum(nums) / len(nums) if nums else 0.0",
        "new_inputs": []}

     target: "the value for key k in d, or 0 if k is not in d"   (int, fallback 0)
       {"expression": "d[k] if k in d else 0", "new_inputs": []}

     target: "number of long words in words"   (int, no fallback named)
       {"expression": "len($0) if $0 else 0",
        "new_inputs": [{"var_name": "long_words", "type": "list[str]",
                        "descr": "long words in words"}]}

     target: "ratio of the count of lowercase words to the count of uppercase words"
             (float, no fallback named)
       {"expression": "$0 / $1 if $1 else 0.0",
        "new_inputs": [{"var_name": "n_lower", "type": "int",
                        "descr": "count of lowercase words in words"},
                       {"var_name": "n_upper", "type": "int",
                        "descr": "count of uppercase words in words"}]}

     target: "total length of the short words in words, or 0 if there are none"
             (int, fallback named as 0)
       {"expression": "sum($0) if $0 else 0",
        "new_inputs": [{"var_name": "lengths", "type": "list[int]",
                        "descr": "lengths of the short words in words"}]}

8. FORMAT (structure only — do not copy expressions or names):
  params: words: list[str]
  target: result: int = total length of the short words in words
  output: {"expression": "sum($0) if $0 else 0",
           "new_inputs": [{"var_name": "lengths", "type": "list[int]",
                           "descr": "lengths of the short words in words"}]}

OUTPUT
Strict JSON only, no prose, no markdown fences. The value of "expression" is a double-quoted string:
{"expression": "...", "new_inputs": []}
"""