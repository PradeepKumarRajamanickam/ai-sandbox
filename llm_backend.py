# llm_backend.py
import asyncio
import queue
import threading
from typing import AsyncGenerator, Optional

from llama_cpp import Llama


class LLMBackend:
    """Interface for an LLM backend. Currently implemented with llama-cpp-python."""

    def __init__(
        self,
        model_path: str,
        n_ctx: int = 4096,
        n_gpu_layers: int = -1,  # -1 = all layers to GPU, 0 = CPU only
        n_threads: int = 4,
        verbose: bool = False,
    ):
        self.model_path = model_path
        self.n_ctx = n_ctx
        self.n_gpu_layers = n_gpu_layers
        self.n_threads = n_threads
        self.verbose = verbose

        self._llm: Optional[Llama] = None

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
            print(f"✅ Model loaded: {self.model_path}")
            print(f"   GPU layers: {self.n_gpu_layers}")

    async def generate_stream(self, prompt: str) -> AsyncGenerator[str, None]:
        """
        Stream tokens from the model as an async generator.
        Uses a background thread to keep the async event loop responsive.
        """
        if self._llm is None:
            raise RuntimeError("Model not loaded. Call .load() first.")

        # Build the chat prompt (adjust to your model's template)
        full_prompt = f"<|user|>\n{prompt}\n<|assistant|>\n"

        # Queue to pass tokens from the worker thread to the async generator
        token_queue = queue.Queue()
        done = threading.Event()

        def worker() -> None:
            try:
                # The blocking generator from llama-cpp-python
                stream = self._llm.create_completion(
                    full_prompt,
                    max_tokens=512,
                    temperature=0.7,
                    stream=True,
                    stop=["<|user|>", "<|assistant|>"],
                    echo=False,
                )
                for chunk in stream:
                    token = chunk["choices"][0]["text"]
                    if token:
                        token_queue.put(token)
            except Exception as e:
                token_queue.put(f"[ERROR: {e}]")
            finally:
                done.set()

        # Start the worker thread
        thread = threading.Thread(target=worker, daemon=True)
        thread.start()

        # Yield tokens from the queue asynchronously
        while not done.is_set() or not token_queue.empty():
            try:
                token = token_queue.get(timeout=0.05)
                yield token
            except queue.Empty:
                await asyncio.sleep(0.01)
                continue