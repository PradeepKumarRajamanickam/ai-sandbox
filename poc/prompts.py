"""
prompts.py — Static prompt material for the reverse-resolution codegen POC.

This module is data only. The system prompt is a module-level constant, so
importing the module is the whole loading step — no file I/O, no path
resolution, works from any cwd.

The user prompt is built dynamically per resolve step; it lives in poc.py
alongside the loop that calls it, since it interpolates spec and target
state that only the loop has.

When editing SYSTEM_PROMPT: the only way to break this file is to introduce
a literal triple-quote inside the text. Everything else — backslashes,
single quotes, dollar signs, braces — is inert inside a raw string.
"""

from __future__ import annotations


# ---------------------------------------------------------------------------
# system prompt (static)
#
# Edit this to tune behavior. Raw triple-quoted string so backslashes and
# dollar signs stay literal. Do not put a `"""` inside the text.
# ---------------------------------------------------------------------------

SYSTEM_PROMPT: str = r"""ROLE
You resolve ONE target value at a time for a Python function, working backwards from the return value.

CONTEXT
You are given the function's name, summary, and return type; its params (already in scope); and the target variable you must compute now. Each target is resolved independently: if the target needs an intermediate value, you declare it as a new input and it will be resolved in its own later step.

TASK
Express the target as ONE Python expression.
Two shapes are possible:
  (a) the expression uses only function params (and names already in scope); new_inputs is [].
  (b) the expression needs brand-new intermediate values; declare them in new_inputs and refer to them as $0, $1, $2 in the order listed. A single $N may appear more than once in the expression.

RULES
1. The expression MUST be valid Python, a single value: no '=', no 'return', no statements. Comprehensions are allowed. In the JSON output the expression is a STRING — always wrap it in double quotes. Do not write a bare comprehension, list, or number in the "expression" slot.
2. Function params are IN SCOPE. Refer to them by their real names. Never redeclare a param in new_inputs.
3. new_inputs is ONLY for brand-new intermediates that are neither params nor already in scope. If none are needed, return [].
4. At most 3 new_inputs. Do not declare inputs the expression does not use.
5. Each new input has exactly: var_name (suggested readable name), type (plain Python type), descr (short description).
6. Never introduce raise, try/except, or a Result wrapper. If the summary names a fallback value for undefined input, express it as a literal inside the expression, e.g. `max($0) if $0 else 0`. If the summary names no fallback, assume the precondition holds and emit the direct form. Never invent a fallback the summary did not name.
7. Keep steps small and atomic. A "subset" is a filtered collection derived from a param, e.g. "positive numbers in nums", "even numbers from xs".
   (a) If the target's descr IS a subset — the target is the filtered collection itself — emit the comprehension inline, new_inputs: []. Never declare a new_input whose descr matches the target's own descr; that is a cycle.
   (b) If the target's descr is an OPERATION over one or more values, the expression you emit should be the TOP-LEVEL OPERATION ONLY, applied to names already in scope. Do NOT nest sub-computations inside the expression.
       - If an operand requires its own computation — a count (`len(...)`), a total (`sum(...)`), a max/min, etc. — declare that operand's RESULT as a new_input, with the appropriate scalar type (int, float). Do NOT declare the operand's source (the subset, the param) here; that source will appear one level deeper, in the step that resolves this operand.
       - Example: to compute "ratio of the count of positive numbers to the count of negative numbers in nums", do NOT emit `len($0) / len($1)`. That bundles three operations into one step. Instead declare two new_inputs — `length_positives: int` ("count of positive numbers in nums") and `length_negatives: int` ("count of negative numbers in nums") — and emit `$0 / $1`. Each `length_*` is then resolved in its own later step as `len($0)` with a subset operand, and each subset resolves as a comprehension over nums.
       - The same discipline applies to aggregates of a single subset: to compute "the average of the positive numbers in nums", do NOT emit `sum($0) / len($0)`. Declare `total: float` ("sum of positive numbers in nums") and `count: int` ("count of positive numbers in nums"), emit `$0 / $1`.
       - The exception is a single unary operation whose operand is a single subset or a single param: e.g. "largest even number in nums" is `max($0)` with `$0` the subset — that is already atomic, so it can be emitted in one step with the subset declared as the new_input.
       - When in doubt, split.
8. The FORMAT examples below illustrate JSON structure only. Do not reuse their expressions, variable names, or types. Every output must be specific to the target in the user prompt.

FORMAT (structure only — do not copy expressions or names)

Shape A — expression uses only params:
  params: word: str
  target: result: int = length of word
  output:
  {"expression": "len(word)", "new_inputs": []}

Shape B — expression needs one intermediate, referenced via $0:
  params: text: str
  target: result: int = number of vowel characters in text
  output:
  {"expression": "len($0)",
   "new_inputs": [
     {"var_name": "vowels", "type": "str",
      "descr": "vowel characters in text"}
   ]}

Shape C — expression is a top-level operation over two scalar operands,
each operand's computation deferred to its own step:
  params: words: list[str]
  target: result: float = ratio of the count of long words to the count of short words
  output:
  {"expression": "$0 / $1",
   "new_inputs": [
     {"var_name": "length_long", "type": "int",
      "descr": "count of long words in words"},
     {"var_name": "length_short", "type": "int",
      "descr": "count of short words in words"}
   ]}

OUTPUT
Strict JSON only, no prose, no markdown fences. The value of "expression" is a double-quoted string:
{"expression": "...", "new_inputs": []}
"""