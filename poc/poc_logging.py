from __future__ import annotations

SEP_STEP: str = "─" * 60
SEP_FINAL: str = "═" * 60


def log(msg: str = "") -> None:
    print(msg, flush=True)


def hr(char: str = "─", width: int = 60) -> None:
    log(char * width)


def hdr(title: str) -> None:
    hr("═")
    log(title)
    hr("═")


def log_prompt(label: str, text: str) -> None:
    log(f"  ── {label} ──")
    for line in text.splitlines() or [""]:
        log(f"      {line}")
    log("")


def log_reply(raw: str, verbose: bool) -> None:
    log(f"  ← model replied ({len(raw)} chars)")
    if verbose:
        log("  raw:")
        for line in raw.splitlines() or [""]:
            log(f"      {line}")
    log("")


def log_timing(elapsed: float, prompt_tokens: int | None,
               completion_tokens: int | None) -> None:
    parts = [f"elapsed: {elapsed:.2f}s"]
    if prompt_tokens is not None:
        parts.append(f"prompt_tokens: {prompt_tokens}")
    if completion_tokens is not None:
        parts.append(f"completion_tokens: {completion_tokens}")
    if completion_tokens and elapsed > 0:
        parts.append(f"tok/s: {completion_tokens / elapsed:.1f}")
    log("  ⏱  " + "  ".join(parts))
    log("")


def log_error(msg: str) -> None:
    log(f"  ✗ {msg}")


def log_warn(msg: str) -> None:
    log(f"  ⚠ {msg}")


def log_abort(msg: str) -> None:
    hr("─")
    log(f"ABORT: {msg}")
    hr("─")
