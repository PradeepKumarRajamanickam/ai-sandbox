# layout.py
"""Pure layout for the chat TUI: CSS + widget composition only.

No backend calls, no event handlers, no state transitions live here — just
the widget tree. Mix `ChatLayout` into an App/Screen that supplies the
actual behaviour (see tui_app.py).
"""
from textual.app import ComposeResult
from textual.containers import Center, Horizontal
from textual.widgets import Footer, Static

from tui.tui_widgets import ChatInput, ChatLog, StatusIcon
from constants import (
    CHAT_AREA_ID,
    ERROR_TEXT_ID,
    INPUT_BOX_ID,
    INPUT_CONTAINER_ID,
    INPUT_PLACEHOLDER,
    LOADING_CONTAINER_ID,
    LOADING_MESSAGE,
    LOADING_TEXT_ID,
    STATE_LOADING,
    STATE_PROCESSING,
    STATE_READY,
    STATUS_ICON_ID,
    ROLE_ASSISTANT,
    ROLE_USER,
)


class ChatLayout:
    """Mixin providing CSS and compose() for the chat screen.

    Stores widget references on `self` (self.chat_area, self.status_icon,
    self.input) for the logic layer to use — this is the only contract
    between the layout and the app that mixes it in.
    """

    CSS = f"""
    #{CHAT_AREA_ID} {{
        height: 1fr;
        background: $surface;
        border: solid $primary;
        padding: 1;
    }}
    #{INPUT_CONTAINER_ID} {{
        height: 5;
        margin-top: 1;
        layout: horizontal;
        align: center middle;
    }}
    #{INPUT_BOX_ID} {{
        width: 1fr;
        height: 5;
    }}
    #{STATUS_ICON_ID} {{
        width: 4;
        height: 5;
        content-align: center middle;
        text-style: bold;
    }}
    #{STATUS_ICON_ID}.{STATE_READY} {{
        color: $success;
    }}
    #{STATUS_ICON_ID}.{STATE_LOADING} {{
        color: #ffffff;
    }}
    #{STATUS_ICON_ID}.{STATE_PROCESSING} {{
        color: #ffffff;
    }}
    #{LOADING_CONTAINER_ID} {{
        height: 1fr;
        align: center middle;
    }}
    #{LOADING_TEXT_ID} {{
        text-align: center;
        margin: 1;
        color: #ffffff;
    }}
    .{ROLE_USER} {{
        color: $success;
    }}
    .{ROLE_ASSISTANT} {{
        color: $secondary;
    }}
    #{ERROR_TEXT_ID} {{
        color: $error;
        text-style: bold;
    }}
    """

    def compose(self) -> ComposeResult:
        with Center(id=LOADING_CONTAINER_ID):
            yield Static(LOADING_MESSAGE, id=LOADING_TEXT_ID)

        self.chat_area = ChatLog(id=CHAT_AREA_ID)
        yield self.chat_area

        with Horizontal(id=INPUT_CONTAINER_ID):
            self.status_icon = StatusIcon(id=STATUS_ICON_ID)
            yield self.status_icon

            self.input = ChatInput(
                placeholder=INPUT_PLACEHOLDER, id=INPUT_BOX_ID, disabled=True
            )
            yield self.input

        yield Footer()