Title: Method and System for Context-Pruned Reverse-Resolution Program Generation Within a Bounded Working Set
FIELD

Computer-implemented generation of a target program in a target programming language using a generative language model, and in particular controlling the input context supplied to such a model so as to bound peak memory residency during generation.
BACKGROUND

Conventional machine-assisted program generation supplies an entire function specification to a language model in a single inference and requests the complete function body. Three technical disadvantages follow.

First, the input context grows with specification complexity, so peak memory residency of the inference process — principally the key-value cache — grows with the specification and can exceed the memory of the target hardware.

Second, generative models exhibit degraded recall for information in the interior of a long context, so constraints stated early in a long specification are omitted from the output.

Third, single-pass generation yields an indivisible function body; an error in any sub-computation contaminates the whole, and there is no point at which the output can be checked against a declared intermediate type.

Consequently, specifications whose combined dependency chain exceeds the model's context window cannot be generated at all on memory-constrained hardware. What is needed is a generation method whose peak working set is bounded independently of specification complexity.
SUMMARY

A function is resolved backwards from its declared return value, one single-expression step at a time, with the context at each inference pruned to the specification metadata and the single target being resolved.

A resolution stack is initialised with a root target. At each iteration a target is popped, classified by declared type into a collection class or a scalar class, and routed to a corresponding system instruction set. A per-step input context is constructed containing only the specification and the popped target, excluding every expression obtained in preceding iterations. The model returns one expression and zero or more typed new input declarations, which are validated, subjected to a cycle guard, name-normalised and placeholder-substituted, and pushed onto the stack in reverse declaration order. The records are reversed into a topological assembly order, assembled, syntax-checked and executed against test cases.

Because the per-step context excludes preceding expressions, its size is bounded by the specification and the target alone and does not grow with dependency depth. Peak working set is thereby bounded at a constant independent of chain length, permitting generation on hardware whose memory cannot accommodate the single-pass equivalent, at the cost of a number of sequential inferences that grows with the chain.
TECHNICAL EFFECTS

## TECHNICAL EFFECTS

| # | Effect | Mechanism (cause in the claims) | Metric | Single-pass baseline | Present method | Result |
|---|---|---|---|---|---|---|
| E1 | **Bounded peak working set** | Per-step input context excludes all expressions from preceding iterations (claim 1(c)(iii)) | Maximum prompt tokens per inference, and maximum KV-cache occupancy in MB, each plotted against dependency-chain depth | Grows with specification length; [max tokens = ___; max KV = ___ MB] | Constant in depth; [max tokens = ___; max KV = ___ MB] | Flat line; bound = [___] tokens / [___] MB, independent of depth 1..[N] |
| E2 | **Generation beyond the model's context window** | Bounded per-step context (claim 1(c)(iii)) | Test-case pass rate on specifications whose single-pass prompt exceeds the model's context window | [0% — no valid program generated; spec exceeds window] | [___% pass rate] | Method generates passing programs where single-pass yields none |
| E3 | **Confined erroneous output** | One expression per iteration (1(c)(v)); type routing (1(c)(ii)); cycle guard (1(c)(vii)); syntax check (1(f)) | Syntax-error rate; test-case pass rate; rate of references to undeclared or non-existent symbols | [___% syntax error; ___% pass; ___ undeclared refs/function] | [___% syntax error; ___% pass; ___ undeclared refs/function] | [___] |
| E4 | **Deployability at equal accuracy on memory-constrained hardware** | Bounded working set (E1) | Pass rate versus model parameter count, both arms, at matched pass rate | [model size ___ reaches ___% pass; peak residency ___ MB] | [model size ___ reaches ___% pass; peak residency ___ MB] | Equal pass rate at [___×] lower parameter count and [___×] lower peak residency |
| E5 | **Reduced redundant computation** | Internal index populated during resolution (claim 19); record merging (claim 15) | Duplicate-record count per function, before and after normalisation; retrieval hit rate | n/a | [___ duplicates before; ___ after; ___% hit rate] | [___] |

### Reported but not claimed

The following are disclosed as costs of the method and are not relied upon as technical effects.

| Quantity | Direction | Measurement |
|---|---|---|
| Total tokens per function | May increase — N sequential inferences replace one | [___ tokens] vs [___ tokens] single-pass |
| Wall-clock latency (median / p95) | May increase — inferences are strictly sequential along the dependency chain | [___ s / ___ s] vs [___ s] single-pass |
| Total energy | Indeterminate | [___] vs [___] |


DETAILED DESCRIPTION
Definitions

Target — a value to be computed, comprising a stable identity, a display name, a declared type and a description.

Step — one iteration, producing one expression for one target and zero or more new input declarations.

New input declaration — a record comprising a suggested name, a declared type and a description, referring to an intermediate value.

Placeholder token — a token occurring in an expression referring to one of the new input declarations of that step.

Per-step input context — the sole user-role content supplied to the model at a step.

Target class — collection class (ordered sequence, unordered set, tuple, key-value mapping) or scalar class (all remaining types, including character strings).

Target programming language — the language of the generated program. Declared types, expression constraints, guard forms, predefined identifiers and the syntax check are all interpreted with respect to it. The method is not tied to any particular target language; each is one configuration of these language-dependent parameters.
Architecture

A specification store holds, per function, an identifier, a description, a parameter list with declared types and descriptions, a declared return type, and test cases. A resolver maintains a resolution stack, a resolved-record map keyed by stable identity, and an ordered record list. A type router selects one of a plurality of system instruction sets. A retrieval gate serves a symbol block from two indices. A validator enforces expression constraints. A cycle guard, a name allocator, a placeholder substituter, a graph normaliser, an assembler, a syntax checker and a case runner complete the pipeline.
Step A — Initialisation

A root target is created with the reserved identity of the return value, the declared return type and the specification description, and pushed onto the stack. The used-name set is initialised to the parameter names plus the reserved return name.
Step B — Pop and classification

A target is popped. If its name is a parameter name it is a leaf and the step is skipped. If its identity is already resolved with an identical type the step is skipped; if resolved with a different type the method aborts with a type-conflict diagnostic.
Step C — Type routing

The target class is determined from the declared type. A collection-class target is routed to a first instruction set constraining the expression to a collection-construction expression iterating over a source collection and applying at least one filter condition. A scalar-class target is routed to a second instruction set constraining the expression to a single guarded operation and deferring filtered collections to new input declarations.
Step D — Context pruning

The per-step input context contains only the function identifier, description and return type, the parameter list with types and descriptions, the current target, and the retrieved symbol block of Step D′. It excludes every expression obtained in preceding iterations and every prior model output. Its size is therefore a function of the specification, the target and a fixed retrieval budget, and does not grow with chain depth. This is the source of the bounded working set.
Step D′ — Gated, budgeted symbol retrieval

Retrieval is governed by an ordered policy, because the two indices answer different questions: an internal entry denotes a value already computed and available for reference; an external entry denotes an operation available for invocation. A single similarity score cannot distinguish these intents, so they are separated by precedence.

(a) The description of the popped target is compared against internal index descriptions under a normalised-equality relation — token-set equality after case folding, whitespace collapsing and stop-word removal. On match the entry is admitted and external retrieval is skipped. Because both sides are drawn from one description vocabulary produced by the method itself, this comparison is deterministic and requires no similarity model.

(b) Otherwise, external candidates are filtered by declared-type compatibility — a candidate is admitted only where its declared return type is assignable to the target's declared type, or a parameter type of the candidate is assignable from a type available in the per-step context — and only then ranked by description similarity and truncated to the budget.

(c) Otherwise no symbol is admitted and the expression is formed from parameters and new input declarations.

The external index is restricted to public application-programming-interface entries each comprising a symbol name, a declared signature, a description and a version, and excluding a symbol body; because it changes only with a dependency version it is built once and reused. The internal index is derived from source under edit, refreshed on a change signal, and populated during resolution from the name, declared type and description of each resolved record, so that a target popped subsequently is retrievable against a description produced by an earlier iteration.

The admitted block is bounded at K symbols and T tokens, preserving the bound of Step D.
Step E — Inference

The selected instruction set and per-step context are supplied to a generative language model, which returns a structured record comprising an expression field and a new-inputs field, extracted from raw output by a delimiter-matching scanner tolerant of surrounding text.
Step F — Validation

The expression is rejected if empty, if it spans more than one logical line, if it is a control-flow statement, or if it contains an assignment operator of the target language, comparison operators excluded. The new-input list is rejected if it exceeds a maximum of three, or if any element lacks a non-empty name, type and description. A symbol referenced in the expression whose description is dissimilar to the target's description also causes rejection.
Step G — Cycle guard

A step is rejected if a new input declaration refers to the popped target, by equal canonical name or by equal description after whitespace normalisation, converting what would be unbounded recursion into a bounded, diagnosable failure.
Step H — Identity and name allocation

Each target and each resolved record carries a stable identity distinct from its display name. Dependency references, deduplication, cycle detection and retrieval indexing are keyed on identity, so a rename does not invalidate a reference.

Display names are allocated deterministically: sanitised suggested name; on collision, a description-derived name; on further collision, a numeric suffix. Names empty, beginning with a digit, reserved in the target language, predefined in the target language, or already used are replaced; the resulting name is re-validated. Character suffixes are not used. A suggested name matching a parameter is treated as a leaf reference.
Step I — Placeholder substitution

Each placeholder token is replaced by the canonical name of the declaration to which it refers. A reference beyond the number of declarations is a validation failure. A token may occur more than once.
Step J — Recording and reverse push

A resolved record is created holding the target identity, name, type, description, substituted expression and dependency list. Declarations are pushed onto the stack in reverse declaration order, so the first-declared dependency is popped first.
Step K — Graph normalisation

Before assembly: expressions are canonicalised by alpha-renaming to a canonical form; records are grouped by canonical expression together with declared type; records within a group are merged by rewriting dependency references to a surviving identity. The surviving identifier is selected by a deterministic rule preferring the identifier with the greater number of name tokens, then the record whose description has the greater token count, then the earlier record in pop order, and is re-validated against the allocator. Expressions are stateless by construction, so merging is sound. Comparisons are hashed, not pairwise, so the pass is linear.
Step K′ — Bounded extraction

Where the normalised graph exceeds a predetermined node cap, a downward-closed subgraph is relocated behind a new function signature derived mechanically from the cut boundary's declared types: dependencies crossing into the cut become parameters, values crossing out become the return. No further inference occurs and the region is not re-resolved, so the extracted function is covered transitively by the root function's test cases. Extraction is subject to a cap on functions per root function and a cap on nesting depth, with call-graph cycle detection keyed on structural signature. The extracted signature is registered into the internal index under a reserved prefix and its name checked against that index before registration. Cut selection is deterministic.
Step L — Assembly and verification

The record order is re-derived after normalisation and reversed to obtain an assembly order in which each dependency precedes its dependents. The function definition is emitted with the declared signature, one assignment per record in assembly order, and a return of the root target. The program is syntax-checked according to the target language, then executed against the test cases. A case whose expected value is an exception type passes only if the call raises that type; a value case passes only on match, with floating-point tolerance.
Guard policy for scalar steps

The second instruction set includes a guard catalogue mapping division (guarded on the denominator), aggregation (on the collection being non-empty), positional access (on the position range), keyed access (on key membership) and combined aggregation (once, on the collection) to corresponding guarded forms. The fallback is taken from the description where one is named, and from the type default otherwise. A precondition keyword in the description suppresses the guard. The catalogue is presented as worked examples rather than prose alone.
Constraint set for collection steps

The first instruction set constrains the expression to a collection-construction expression and prohibits within it any call applied to the source collection as a whole; element-wise operations are permitted. A value derived from the whole source collection is declared as a new input and referenced by placeholder, which is how a collection step declares a scalar dependency and how a chain alternating between the two classes exceeds depth two.
Worked example

Specification: return the sum of the even numbers in the source collection that exceed its average, or 0 if there are none.

    Root (scalar): sum($0) if $0 else 0; declares even_above_avg.

    even_above_avg (collection): [n for n in nums if n % 2 == 0 and n > $0]; declares avg. The aggregate is hoisted, not inlined.

    avg (scalar): sum(nums) / len(nums) if nums else 0.0.

Assembly order: avg, even_above_avg, root. Depth three, alternating classes, each context holding only the specification and that step's target.
Embodiment in Python (best mode)

Target language Python. Collection-construction expression is a list comprehension. Placeholder token $N. Structured record a JSON object with fields expression and new_inputs. Assignment constraint a lookaround pattern excluding ==, !=, <=, >=, :=. Predefined identifiers are the built-in aggregation, conversion and iteration functions. Syntax check is compilation to bytecode. Exception-typed test cases name Python exception classes. None of these is essential; each is one configuration of the language-dependent parameters.
Measured tradeoff

Disclosed and reported, not claimed: total tokens per function and wall-clock latency may exceed single-pass generation, because the method performs a number of sequential inferences that grows with the chain. The method nevertheless bounds peak residency at a constant independent of chain length, and generates functions whose single-pass equivalent cannot be resident at all. Because the internal index is populated during resolution, later steps reference earlier records rather than reconstructing them, so context per step does not grow with step index.
CLAIMS

1. A computer-implemented method for generating a target program in a target programming language from a natural-language specification, comprising:

(a) storing a specification comprising an identifier, a natural-language description, one or more parameters each associated with a declared type, and a declared return type, the declared types being expressed with respect to the target programming language;

(b) initialising a resolution stack with a root target corresponding to the declared return type, each target comprising a stable identity, a display name, a declared type and a description;

(c) iteratively, until the resolution stack is empty:
(i) popping a target;
(ii) determining a target class from its declared type, the class being one of at least a collection class and a scalar class, and selecting from a plurality of system instruction sets the set corresponding to that class;
(iii) constructing a per-step input context consisting of the specification, the popped target and a symbol block retrieved under a predetermined budget, and excluding every expression obtained in any preceding iteration, whereby a size of the per-step input context is bounded independently of a number of preceding iterations and of a depth of a dependency chain;
(iv) supplying the selected instruction set and the per-step input context to a generative language model;
(v) receiving a response comprising a single expression and zero or more new input declarations, each comprising a suggested name, a declared type and a description;
(vi) validating the single expression against a set of expression constraints and rejecting the iteration on failure;
(vii) applying a cycle guard rejecting the iteration where a new input declaration refers to the popped target;
(viii) allocating a canonical name to each new input declaration, substituting each placeholder token with the canonical name of the declaration to which it refers, recording a resolved record comprising the target identity, the substituted expression and a dependency list, and pushing each declaration onto the stack in reverse declaration order;

(d) reversing an order of the resolved records to obtain an assembly order in which each dependency precedes any record dependent thereon;

(e) assembling the target program by emitting a function definition with the declared parameters and return type and, in the assembly order, one assignment per resolved record followed by a return of the root target;

(f) syntax-checking the assembled program according to the target programming language; and

(g) executing the assembled program against one or more test cases;

wherein exclusion of preceding expressions from the per-step input context bounds peak memory residency of an inference process performing the method at a constant independent of the depth of the dependency chain, and confines an erroneous model output to a single resolved record.

2. The method of claim 1, wherein the collection class comprises ordered sequence, unordered set, tuple and key-value mapping types, and the scalar class comprises all remaining types including character-string types.

3. The method of claim 1, wherein the instruction set for a collection-class target constrains the expression to a collection-construction expression iterating over a source collection and applying at least one filter condition, and prohibits within it a call applied to the source collection as a whole.

4. The method of claim 3, wherein a value derived from the source collection as a whole is declared as a new input declaration of that iteration and referenced by placeholder, whereby a chain alternating between the collection class and the scalar class is formed.

5. The method of claim 1, wherein the instruction set for a scalar-class target comprises a guard catalogue mapping division, aggregation, positional access, keyed access and combined aggregation to corresponding guarded expression forms.

6. The method of claim 5, wherein a fallback of the guarded form is extracted from the description where one is named and is a type default otherwise, and wherein a precondition keyword in the description suppresses emission of the guard.

7. The method of claim 1, wherein the expression constraints reject an expression that is empty, spans more than one logical line, is a control-flow statement, or contains an assignment operator of the target language other than a comparison operator.

8. The method of claim 1, wherein new input declarations per iteration are limited to a predetermined maximum of three.

9. The method of claim 1, wherein the cycle guard rejects the iteration where a canonical name of a declaration equals the name of the popped target or where a normalised description of a declaration equals a normalised description of the popped target.

10. The method of claim 1, further comprising aborting when a popped target matches an already-resolved record having a different declared type.

11. The method of claim 1, wherein stable identities, distinct from display names, are used for dependency reference, deduplication, cycle detection and retrieval indexing; and wherein display-name collisions are resolved by a numeric suffix applied only after a description-derived name has been tried, character suffixes not being used.

12. The method of claim 1, wherein the response is received as a structured record extracted from raw model output by a delimiter-matching scanner tolerant of surrounding text.

13. The method of claim 1, wherein a test case whose expected value is an exception type of the target language is passed only where execution raises that type.

14. The method of claim 1, wherein the expression constraints, guard forms, predefined identifiers and syntax check are configured per target language, whereby the method is applicable to a plurality of target languages.

15. The method of claim 1, further comprising, before assembly: canonicalising the resolved expressions by alpha-renaming; grouping records by canonical expression together with declared type; merging records within a group by rewriting dependency references to a surviving identity; and re-deriving the assembly order from the merged records.

16. The method of claim 15, wherein the surviving identifier is selected by a deterministic rule preferring the identifier having the greater number of name tokens, then the record whose description has the greater token count, then the earlier record in pop order.

17. The method of claim 1, further comprising, where a normalised graph of the resolved records exceeds a predetermined node cap, relocating a downward-closed subgraph behind a new function signature derived mechanically from the declared types crossing the cut boundary, without further inference, subject to a cap on functions per root function and a cap on nesting depth, and with call-graph cycle detection keyed on structural signature.

18. The method of claim 1, wherein retrieval of the symbol block is performed according to an ordered policy:
(a) comparing the description of the popped target against descriptions of entries of an internal index under a normalised-equality relation, and on a match admitting that entry and terminating retrieval;
(b) otherwise filtering entries of an external index by declared-type compatibility with the popped target, ranking the filtered entries by description similarity, and truncating to the predetermined budget; and
(c) otherwise admitting no symbol.

19. The method of claim 18, wherein the external index is restricted to public application-programming-interface entries each comprising a symbol name, a declared signature, a description and a version and excluding a symbol body, and is built once per dependency version and reused; and wherein the internal index is derived from source under edit, refreshed on a change signal, and populated during resolution from the name, declared type and description of each resolved record, whereby a target popped subsequently is retrievable against a description produced by an earlier iteration.

20. The method of claim 18, wherein a symbol referenced in the single expression whose description is dissimilar to the description of the popped target causes a validation failure at step (c)(vi).

21. A system for generating a target program in a target programming language from a natural-language specification, comprising: a specification store; a resolver maintaining a resolution stack, a resolved-record map keyed on stable identity and an ordered record list; a type router selecting one of a plurality of system instruction sets from a target class; a retrieval gate serving a bounded symbol block from an internal index and an external index; a validator enforcing expression constraints; a cycle guard; a name allocator; a placeholder substituter; a graph normaliser; an assembler emitting the program in a topological assembly order; a syntax checker; and a case runner, the system being configured to perform the method of claim 1.

22. A non-transitory computer-readable medium storing instructions that, when executed by a processor, cause the processor to perform the method of claim 1.
ABSTRACT

A method generates a target program by resolving a function backwards from its declared return value. A resolution stack is initialised with the return value as root target. At each iteration a target is popped, classified by declared type as a collection class or a scalar class, and routed to a corresponding system instruction set. A per-step input context is constructed containing only the specification, the current target and a budgeted symbol block retrieved under a gated policy, excluding all expressions generated in earlier iterations, so context size is bounded independently of dependency depth and peak memory residency of the inference process is bounded at a constant. A generative language model returns one expression and zero or more typed new input declarations, validated, cycle-guarded, name-normalised and placeholder-substituted, then pushed in reverse order. Records are normalised, optionally extracted into functions under a node cap, reversed into a topological assembly order, assembled, syntax-checked and executed against test cases.