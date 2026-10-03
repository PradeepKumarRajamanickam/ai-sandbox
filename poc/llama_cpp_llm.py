# helpers/llama_cpp_llm.py
"""Sync llama-cpp-python adapter for the codegen POC: a plain function that
builds and returns a `(prompt) -> str` callable, no class.

Not part of the app's real LLM backend (helpers/llm_local_backend.py) - this
is a standalone adapter so poc_run.py can drive the codegen loop directly
against a local GGUF model without going through systems/prompt_processing's
chat-app state (KV-cache singleton, streaming generator), which the codegen
loop doesn't need.
"""
from __future__ import annotations

from typing import Callable, Optional

try:
    from llama_cpp import Llama
except ImportError as e:  # pragma: no cover - environment dependent
    Llama = None
    _import_error = e


def make_llama_llm(
    model_path: str,
    n_ctx: int = 4096,
    n_gpu_layers: int = 0,
    n_threads: Optional[int] = None,
    temperature: float = 0.0,
    max_tokens: int = 400,
    verbose: bool = False,
) -> Callable[[str], str]:
    """Load the model once and return a callable `(prompt) -> str`. One
    independent completion per call - no chat template, no history, so each
    call reflects only its own prompt."""
    if Llama is None:  # pragma: no cover
        raise RuntimeError(
            "llama-cpp-python is not installed. `pip install "
            "llama-cpp-python`."
        ) from _import_error

    llm = Llama(
        model_path=model_path,
        n_ctx=n_ctx,
        n_gpu_layers=n_gpu_layers,
        n_threads=n_threads,
        verbose=verbose,
    )

    def call(prompt: str) -> str:
        out = llm.create_completion(
            prompt,
            temperature=temperature,
            max_tokens=max_tokens,
            stop=["\n\n"],  # the prompt asks for a single-line JSON reply;
                             # a blank line means the model has trailed off
        )
        return out["choices"][0]["text"]

    return call
