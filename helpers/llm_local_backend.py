# llm_backend.py
import asyncio
import queue
import threading
from typing import AsyncGenerator, List, Optional

from llama_cpp import Llama

from constants import (
    DEFAULT_MAX_TOKENS,
    DEFAULT_N_CTX,
    DEFAULT_N_GPU_LAYERS,
    DEFAULT_N_THREADS,
    DEFAULT_TEMPERATURE,
    DEFAULT_VERBOSE,
    ERROR_TOKEN_TEMPLATE,
    GPU_LAYERS_LOG_MSG,
    MODEL_LOADED_BACKEND_MSG,
    TOKEN_QUEUE_IDLE_SLEEP_SECS,
    TOKEN_QUEUE_POLL_TIMEOUT_SECS,
)


class LocalLLMBackend:
    """Interface for an LLM backend. Currently implemented with llama-cpp-python."""

    def __init__(
        self,
        model_path: str,
        n_ctx: int = DEFAULT_N_CTX,
        n_gpu_layers: int = DEFAULT_N_GPU_LAYERS,  # -1 = all layers to GPU, 0 = CPU only
        n_threads: int = DEFAULT_N_THREADS,
        verbose: bool = DEFAULT_VERBOSE,
    ):
        self.model_path = model_path
        self.n_ctx = n_ctx
        self.n_gpu_layers = n_gpu_layers
        self.n_threads = n_threads
        self.verbose = verbose

        self._llm: Optional[Llama] = None
        self._stop_event: Optional[threading.Event] = None

    def load(self) -> None:
        """Lazy‑load the model. Called once at startup."""
        if self._llm is None:
            self._llm = Llama(
                model_path=self.model_path,
                n_ctx=self.n_ctx,
                n_gpu_layers=self.n_gpu_layers,
                n_threads=self.n_threads,
                verbose=self.verbose,
            )
            print(MODEL_LOADED_BACKEND_MSG.format(path=self.model_path))
            print(GPU_LAYERS_LOG_MSG.format(gpu_layers=self.n_gpu_layers))

    def cancel(self) -> None:
        """Signal the in-flight generate_stream() call (if any) to stop.

        Safe to call even if nothing is generating. Because the worker
        thread blocks on llama.cpp between tokens, the stream stops after
        the token currently being computed rather than instantly.
        """
        if self._stop_event is not None:
            self._stop_event.set()

    def reset_context(self) -> None:
        """Wipe the model's internal state (KV cache + evaluated-token
        count), so the next generate_stream() call starts from a clean
        slate instead of building on prior turns.

        Must not be called while a generation is in flight — the worker
        thread and this call would race on the same Llama instance.
        """
        if self._llm is not None:
            self._llm.reset()

    async def generate_stream(
        self,
        full_prompt: str,
        stop: Optional[List[str]] = None,
        temperature: float = DEFAULT_TEMPERATURE,
    ) -> AsyncGenerator[str, None]:
        """
        Stream tokens from the model as an async generator.

        `full_prompt` must already be in whatever format this model expects
        (see prompt_processing_utils.build_prompt) — this method has no
        opinion on chat templates, it just runs inference.

        Uses a background thread to keep the async event loop responsive.
        """
        if self._llm is None:
            raise RuntimeError("Model not loaded. Call .load() first.")

        # Queue to pass tokens from the worker thread to the async generator
        token_queue = queue.Queue()
        done = threading.Event()
        stop_event = threading.Event()
        self._stop_event = stop_event

        def worker() -> None:
            try:
                # The blocking generator from llama-cpp-python
                stream = self._llm.create_completion(
                    full_prompt,
                    max_tokens=DEFAULT_MAX_TOKENS,
                    temperature=temperature,
                    stream=True,
                    stop=stop or [],
                    echo=False,
                )
                for chunk in stream:
                    if stop_event.is_set():
                        break
                    token = chunk["choices"][0]["text"]
                    if token:
                        token_queue.put(token)
            except Exception as e:
                token_queue.put(ERROR_TOKEN_TEMPLATE.format(error=e))
            finally:
                done.set()

        # Start the worker thread
        thread = threading.Thread(target=worker, daemon=True)
        thread.start()

        try:
            # Yield tokens from the queue asynchronously
            while not done.is_set() or not token_queue.empty():
                if stop_event.is_set():
                    break
                try:
                    token = token_queue.get(timeout=TOKEN_QUEUE_POLL_TIMEOUT_SECS)
                    yield token
                except queue.Empty:
                    await asyncio.sleep(TOKEN_QUEUE_IDLE_SLEEP_SECS)
                    continue
        finally:
            # Only clear if this call still owns it (a newer call may have
            # already replaced it).
            if self._stop_event is stop_event:
                self._stop_event = None
