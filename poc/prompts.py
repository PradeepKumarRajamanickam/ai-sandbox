"""
prompts.py — Static prompt material for the reverse-resolution codegen POC.

Two system prompts, routed by target type:

  SYSTEM_PROMPT_COLLECTION — target has a collection type. The expression
      IS the comprehension; new_inputs is [].

  SYSTEM_PROMPT_SCALAR — target has a scalar type. No comprehensions,
      no generator expressions. Filtered collections are declared as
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
6. Never introduce raise, try/except, or a Result wrapper. If the summary names a fallback value for undefined input, express it as a literal inside the expression, e.g. `max($0) if $0 else 0`. If the summary names no fallback, assume the precondition holds and emit the direct form. Never invent a fallback the summary did not name.
"""


# ---------------------------------------------------------------------------
# collection prompt — target has a collection type
# ---------------------------------------------------------------------------

SYSTEM_PROMPT_COLLECTION: str = SHARED_RULES + r"""
7. The target is a COLLECTION. The expression IS the comprehension. new_inputs is [].
       target: "positive numbers in nums"  ->  "[x for x in nums if x > 0]"

8. FORMAT (structure only — do not copy expressions or names):
  params: text: str
  target: result: list[str] = characters in text that are letters
  output: {"expression": "[c for c in text if c.isalpha()]", "new_inputs": []}

OUTPUT
Strict JSON only, no prose, no markdown fences. The value of "expression" is a double-quoted string:
{"expression": "...", "new_inputs": []}
"""


# ---------------------------------------------------------------------------
# scalar prompt — target has a scalar type
# ---------------------------------------------------------------------------

SYSTEM_PROMPT_SCALAR: str = SHARED_RULES + r"""
7. The target is a SCALAR. The expression contains NO comprehension and NO generator expression. If it needs a filtered collection, declare the collection as a new_input and operate on it via $0, $1, ...
       target: "count of positive numbers in nums"
         {"expression": "len($0)",
          "new_inputs": [{"var_name": "positives", "type": "list[int]",
                          "descr": "positive numbers in nums"}]}
       target: "ratio of the count of positives to the count of negatives"
         {"expression": "$0 / $1",
          "new_inputs": [{"var_name": "length_positives", "type": "int",
                          "descr": "count of positive numbers in nums"},
                         {"var_name": "length_negatives", "type": "int",
                          "descr": "count of negative numbers in nums"}]}

8. A guard is allowed on a name in scope, never on a nested computation.

9. FORMAT (structure only — do not copy expressions or names):
  params: words: list[str]
  target: result: float = ratio of the count of long words to the count of short words
  output: {"expression": "$0 / $1",
           "new_inputs": [{"var_name": "length_long", "type": "int",
                           "descr": "count of long words in words"},
                          {"var_name": "length_short", "type": "int",
                           "descr": "count of short words in words"}]}

OUTPUT
Strict JSON only, no prose, no markdown fences. The value of "expression" is a double-quoted string:
{"expression": "...", "new_inputs": []}
"""


# ---------------------------------------------------------------------------
# backward-compat alias
# ---------------------------------------------------------------------------

SYSTEM_PROMPT: str = SYSTEM_PROMPT_SCALAR