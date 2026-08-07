# widgets.py
"""Self-contained, reusable UI widgets for the chat TUI.

These widgets know how to render and animate *themselves*, but they know
nothing about the LLM backend or application state. They expose a small
public API (set_state / add_message / update_last / set_banner) that the
App (logic layer, see tui_app.py) calls into.
"""
from __future__ import annotations

from textual.timer import Timer
from textual.widgets import Static, TextArea

from constants import (
    ROLE_LABELS,
    STATUS_READY_GLYPH,
    STATUS_SPINNER_CHARS,
    STATUS_SPINNER_INTERVAL_SECS,
    STATE_READY,
    VALID_STATUS_STATES,
)


class StatusIcon(Static):
    """A small icon that shows a spinner (loading/processing) or a ready
    glyph. Owns its own animation timer — callers just call `set_state`.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(STATUS_READY_GLYPH, *args, **kwargs)
        self._spinner_index = 0
        self._timer: Timer | None = None
        self._state = STATE_READY
        self.add_class(STATE_READY)

    def on_mount(self) -> None:
        self._timer = self.set_interval(STATUS_SPINNER_INTERVAL_SECS, self._tick)

    def _tick(self) -> None:
        if self._state == STATE_READY:
            return
        self._spinner_index = (self._spinner_index + 1) % len(STATUS_SPINNER_CHARS)
        self.update(STATUS_SPINNER_CHARS[self._spinner_index])

    def set_state(self, state: str) -> None:
        """state: 'ready' | 'loading' | 'processing'"""
        if state not in VALID_STATUS_STATES:
            raise ValueError(f"Unknown status state: {state!r}")
        self._state = state
        self.remove_class(*VALID_STATUS_STATES)
        self.add_class(state)
        self.update(
            STATUS_READY_GLYPH if state == STATE_READY else STATUS_SPINNER_CHARS[self._spinner_index]
        )


class ChatLog(TextArea):
    """A read-only, auto-scrolling transcript of a chat conversation.

    Owns the (role, text) message list and the formatting/scrolling logic
    that used to live inline in the App.
    """

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("read_only", True)
        super().__init__(*args, **kwargs)
        self._messages: list[tuple[str, str]] = []

    def add_message(self, role: str, text: str) -> None:
        self._messages.append((role, text))
        self._render()

    def update_last(self, role: str, text: str) -> None:
        if not self._messages:
            self.add_message(role, text)
            return
        self._messages[-1] = (role, text)
        self._render()

    def set_banner(self, text: str) -> None:
        """Replace the whole log with a single banner line (e.g. a ready message)."""
        self._messages = []
        self.text = text
        self._scroll_to_end()

    def clear_log(self) -> None:
        """Drop all messages and blank the transcript."""
        self._messages = []
        self.text = ""
        self._scroll_to_end()

    def _render(self) -> None:
        lines = []
        for role, text in self._messages:
            label = ROLE_LABELS.get(role, role)
            lines.append(f"{label}: {text}")
        self.text = "\n".join(lines) + ("\n" if lines else "")
        self._scroll_to_end()

    def _scroll_to_end(self) -> None:
        doc = self.document
        if doc.line_count > 0:
            last_line = doc.line_count - 1
            last_col = len(doc.lines[last_line]) if doc.lines else 0
            self.cursor_location = (last_line, last_col)
            self.scroll_to(last_col, last_line)
