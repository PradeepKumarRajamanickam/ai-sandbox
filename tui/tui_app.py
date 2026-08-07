# tui_app.py
"""Application logic for the chat TUI.

This file only wires the LLM backend to the widgets defined in layout.py /
widgets.py. It never constructs widgets or touches CSS directly — it calls
the small public API each widget exposes (set_state, add_message, etc).
"""
from textual import on
from textual.app import App
from textual.binding import Binding
from textual.widgets import Input

from tui.tui_layout import ChatLayout
from helpers.llm_local_backend import LocalLLMBackend
from constants import (
    CONTEXT_CLEARED_BANNER,
    INTERRUPTED_SUFFIX,
    LOADING_CONTAINER_ID,
    LOADING_TEXT_ID,
    MODEL_LOAD_FAILED_MSG,
    READY_BANNER,
    ROLE_ASSISTANT,
    ROLE_USER,
    STATE_PROCESSING,
    STATE_READY,
    STATE_LOADING,
)


class ChatTUI(ChatLayout, App):
    # priority=True makes these fire even while the Input widget has focus,
    # instead of being swallowed as a "blur"/text-editing key by Input itself.
    BINDINGS = [
        Binding("escape", "interrupt", "Stop generating", priority=True),
        Binding("ctrl+l", "clear_context", "Clear context", priority=True),
    ]

    def __init__(self, backend: LocalLLMBackend):
        super().__init__()
        self.backend = backend
        self._gen_worker = None
        self._interrupted = False

    def on_mount(self) -> None:
        self.status_icon.set_state(STATE_LOADING)
        self.run_worker(self._load_model())

    async def _load_model(self) -> None:
        try:
            self.backend.load()
        except Exception as e:
            self.query_one(f"#{LOADING_TEXT_ID}").update(
                MODEL_LOAD_FAILED_MSG.format(error=e)
            )
            return

        self.query_one(f"#{LOADING_CONTAINER_ID}").display = False
        self.chat_area.display = True
        self.chat_area.set_banner(READY_BANNER)

        self.input.disabled = False
        self.status_icon.set_state(STATE_READY)
        self.input.focus()

    @on(Input.Submitted)
    def on_input_submitted(self, event: Input.Submitted) -> None:
        user_text = event.value.strip()
        if not user_text or self.input.disabled:
            return

        self.input.value = ""
        self.input.disabled = True
        self.status_icon.set_state(STATE_PROCESSING)

        self.chat_area.add_message(ROLE_USER, user_text)
        self.chat_area.add_message(ROLE_ASSISTANT, "")
        self._interrupted = False
        self._gen_worker = self.run_worker(self._stream_assistant_response(user_text))

    def action_interrupt(self) -> None:
        """Bound to Escape. Stops an in-flight generation, if any."""
        if not self.input.disabled:
            return  # nothing is generating right now
        self._interrupted = True
        self.backend.cancel()

    def action_clear_context(self) -> None:
        """Bound to Ctrl+L. Wipes both the on-screen transcript and the
        model's internal KV-cache/token state, so the next message starts
        a fresh conversation instead of continuing this one.

        Ignored while a generation is in flight, since resetting the
        model's state out from under the worker thread mid-stream would
        race with it.
        """
        if self.input.disabled:
            return
        self.backend.reset_context()
        self.chat_area.clear_log()
        self.chat_area.set_banner(CONTEXT_CLEARED_BANNER)
        self.input.focus()

    async def _stream_assistant_response(self, user_prompt: str) -> None:
        assistant_reply = ""
        async for token in self.backend.generate_stream(user_prompt):
            assistant_reply += token
            self.chat_area.update_last(ROLE_ASSISTANT, assistant_reply)

        if self._interrupted:
            assistant_reply += INTERRUPTED_SUFFIX
            self.chat_area.update_last(ROLE_ASSISTANT, assistant_reply)
            self._interrupted = False

        self._gen_worker = None
        self.input.disabled = False
        self.status_icon.set_state(STATE_READY)
        self.input.focus()