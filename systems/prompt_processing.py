# systems/prompt_processing.py
"""Orchestrator for chat generation. This is the public API the TUI calls
to send/receive messages, interrupt generation, and clear context.

Owns the module-level LocalLLMBackend singleton and coordinates it with
utils/utils_prompt_processing.py (pure prompt formatting) and
helpers/llm_local_backend.py (the actual inference resource). Neither of
those two knows about the other; this module is what wires them together
and holds the state (which instance exists, its lifecycle) that a
stateless utils/ module isn't supposed to hold.
"""
from typing import AsyncGenerator, Optional

from constants import (
    DEFAULT_N_CTX,
    DEFAULT_N_GPU_LAYERS,
    DEFAULT_N_THREADS,
    DEFAULT_TEMPERATURE,
    DEFAULT_VERBOSE,
)
from helpers.llm_local_backend import LocalLLMBackend
from utils.utils_prompt_processing import build_prompt, get_stop_tokens

_backend: Optional[LocalLLMBackend] = None


def _require_backend() -> LocalLLMBackend:
    if _backend is None:
        raise RuntimeError(
            "systems.prompt_processing.init(MODEL_PATH) must be called "
            "before using this module."
        )
    return _backend


def init(
    model_path: str,
    n_ctx: int = DEFAULT_N_CTX,
    n_gpu_layers: int = DEFAULT_N_GPU_LAYERS,
    n_threads: int = DEFAULT_N_THREADS,
    verbose: bool = DEFAULT_VERBOSE,
) -> None:
    """Construct the module-level backend singleton. Call once, at startup,
    before load_model() / send_message() / interrupt() / clear_context().

    Does NOT load the model — that's a separate, slower step (see
    load_model()) so callers can run it off the UI thread / in a worker.
    """
    global _backend
    _backend = LocalLLMBackend(
        model_path=model_path,
        n_ctx=n_ctx,
        n_gpu_layers=n_gpu_layers,
        n_threads=n_threads,
        verbose=verbose,
    )


def load_model() -> None:
    """Blocking call that loads the model into memory. Call init() first.

    This is synchronous/blocking (it's a large file read + allocation), so
    callers on an event loop should run it in a worker/thread rather than
    awaiting it directly.
    """
    _require_backend().load()


async def send_message(
    user_prompt: str, temperature: float = DEFAULT_TEMPERATURE
) -> AsyncGenerator[str, None]:
    """Format `user_prompt` for the model and stream back response tokens."""
    backend = _require_backend()
    full_prompt = build_prompt(user_prompt)
    async for token in backend.generate_stream(
        full_prompt, stop=get_stop_tokens(), temperature=temperature
    ):
        yield token


def interrupt() -> None:
    """Stop the in-flight send_message() stream, if any."""
    if _backend is not None:
        _backend.cancel()


def clear_context() -> None:
    """Wipe the model's internal KV-cache/token state. Do not call while a
    send_message() stream is in flight (see LocalLLMBackend.reset_context).
    """
    if _backend is not None:
        _backend.reset_context()
