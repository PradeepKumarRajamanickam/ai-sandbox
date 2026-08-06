# layout.py
"""Pure layout for the chat TUI: CSS + widget composition only.

No backend calls, no event handlers, no state transitions live here — just
the widget tree. Mix `ChatLayout` into an App/Screen that supplies the
actual behaviour (see tui_app.py).
"""
from textual.app import ComposeResult
from textual.containers import Center, Horizontal
from textual.widgets import Footer, Input, Static

from tui.tui_widgets import ChatLog, StatusIcon


class ChatLayout:
    """Mixin providing CSS and compose() for the chat screen.

    Stores widget references on `self` (self.chat_area, self.status_icon,
    self.input) for the logic layer to use — this is the only contract
    between the layout and the app that mixes it in.
    """

    CSS = """
    #chat-area {
        height: 1fr;
        background: $surface;
        border: solid $primary;
        padding: 1;
    }
    #input-container {
        height: 3;
        margin-top: 1;
        layout: horizontal;
        align: center middle;
    }
    #input-box {
        width: 1fr;
        height: 3;
    }
    #status-icon {
        width: 4;
        height: 3;
        content-align: center middle;
        text-style: bold;
    }
    #status-icon.ready {
        color: $success;
    }
    #status-icon.loading {
        color: #ffffff;
    }
    #status-icon.processing {
        color: #ffffff;
    }
    #loading-container {
        height: 1fr;
        align: center middle;
    }
    #loading-text {
        text-align: center;
        margin: 1;
        color: #ffffff;
    }
    .user {
        color: $success;
    }
    .assistant {
        color: $secondary;
    }
    #error-text {
        color: $error;
        text-style: bold;
    }
    """

    def compose(self) -> ComposeResult:
        with Center(id="loading-container"):
            yield Static("⏳ Loading model… please wait.", id="loading-text")

        self.chat_area = ChatLog(id="chat-area")
        yield self.chat_area

        with Horizontal(id="input-container"):
            self.status_icon = StatusIcon(id="status-icon")
            yield self.status_icon

            self.input = Input(
                placeholder="Type your message…", id="input-box", disabled=True
            )
            yield self.input

        yield Footer()
