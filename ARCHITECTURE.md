# Architecture

## Folder responsibilities

| Folder | Owns | Holds state? | Imports from |
|---|---|---|---|
| `utils/` | Pure functions — data in, data out | **Never** | nothing but `constants.py` |
| `helpers/` | Low-level resources (a loaded model, a thread, a connection) | Yes, internally, behind a class | nothing but `constants.py` |
| `systems/` | Orchestration — owns *which* helper instance exists, coordinates it with one or more `utils/` | Yes, via a module-level singleton | `utils/`, `helpers/`, `constants.py` |
| `tui/` | Frontend — widgets, layout, key bindings, event wiring | UI state only (widget refs, disabled/loading flags) | `systems/` only |
| `data/` | Static predefined data (JSON, CSV, prompt templates, etc.) | — | — |
| `main.py` | CLI entry point: parse args, call `systems.*.init()`, run the app | — | `systems/` |
| `constants.py` | Every magic string/number/id used anywhere | — | nothing |

## Import direction (one-way, enforced by convention)

```
tui/  ──▶  systems/  ──▶  utils/
                       ╲─▶  helpers/
```

`tui/` never imports `helpers/` or `utils/` directly. `utils/` never imports
`helpers/` or `systems/`. If you find yourself about to break this, the fix
is almost always "move this logic into `systems/`," not "add another import."

## Why `utils/` public APIs are function-based, not classes

A `utils/` module's contract is: **given the same input, always return the
same output — no memory of anything.** No instance to construct, no state
that could go stale, no lifecycle to manage. That's what makes it "public
API" grade:

- **Call sites stay trivial.** `build_prompt(text)` vs. instantiate a
  formatter object first, hold a reference to it, pass it around.
- **Trivially testable.** No setup/teardown, no mocking a resource — just
  assert on the return value.
- **Swappable underneath.** `helpers/llm_local_backend.py` can be replaced
  entirely (different inference engine, remote API, whatever) and every
  `utils/` function stays correct, because none of them know it exists.

The moment a module needs to *own* something — a live model in memory, a
singleton that only one call site should construct — it no longer fits
`utils/`'s contract. That state has to live somewhere, and that somewhere
is `systems/`: a `systems/*.py` module is allowed a module-level singleton
and an `init()` because its whole job is coordinating stateful resources
on behalf of the stateless layer above it.

## Current example

- `utils/utils_prompt_processing.py` — `build_prompt()`, `get_stop_tokens()`.
  Pure string transforms. No idea a model even exists.
- `helpers/llm_local_backend.py` — `LocalLLMBackend`. Owns the loaded
  `Llama` instance and the generation thread. Doesn't know what a chat
  template looks like.
- `systems/prompt_processing.py` — owns the one `LocalLLMBackend` singleton,
  calls `utils/` to format the prompt, calls the singleton to run it. This
  is the only module `tui/` talks to for generation.
