# tui_app.py
"""Application logic for the chat TUI.

This file only wires the LLM backend to the widgets defined in layout.py /
widgets.py. It never constructs widgets or touches CSS directly — it calls
the small public API each widget exposes (set_state, add_message, etc).
"""
from textual import on
from textual.app import App
from textual.widgets import Input

from tui.tui_layout import ChatLayout
from system.llm_backend import LLMBackend


class ChatTUI(ChatLayout, App):
    def __init__(self, backend: LLMBackend):
        super().__init__()
        self.backend = backend

    def on_mount(self) -> None:
        self.status_icon.set_state("loading")
        self.run_worker(self._load_model())

    async def _load_model(self) -> None:
        try:
            self.backend.load()
        except Exception as e:
            self.query_one("#loading-text").update(f"❌ Failed to load model: {e}")
            return

        self.query_one("#loading-container").display = False
        self.chat_area.display = True
        self.chat_area.set_banner("🤖 Assistant ready! Type your message below.")

        self.input.disabled = False
        self.status_icon.set_state("ready")
        self.input.focus()

    @on(Input.Submitted)
    def on_input_submitted(self, event: Input.Submitted) -> None:
        user_text = event.value.strip()
        if not user_text or self.input.disabled:
            return

        self.input.value = ""
        self.input.disabled = True
        self.status_icon.set_state("processing")

        self.chat_area.add_message("user", user_text)
        self.chat_area.add_message("assistant", "")
        self.run_worker(self._stream_assistant_response(user_text))

    async def _stream_assistant_response(self, user_prompt: str) -> None:
        assistant_reply = ""
        async for token in self.backend.generate_stream(user_prompt):
            assistant_reply += token
            self.chat_area.update_last("assistant", assistant_reply)

        self.input.disabled = False
        self.status_icon.set_state("ready")
        self.input.focus()
