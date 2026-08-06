# tui_app.py
from textual import on
from textual.app import App, ComposeResult
from textual.containers import Center, Horizontal
from textual.widgets import Header, Footer, Input, TextArea, Static
from textual.timer import Timer

from llm_backend import LLMBackend

class ChatTUI(App):
    #region CSS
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
    /* Set spinner colors to white for loading and processing states */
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
        color: #ffffff; /* Optional: makes initial loading text white too */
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
    #endregion
    
    def __init__(self, backend: LLMBackend):
        super().__init__()
        self.backend = backend
        
        # Braille pattern spinner (very smooth animation)
        self.spinner_chars = ["⣾", "⣽", "⣻", "⢿", "⡿", "⣟", "⣯", "⣷"]
        self.spinner_index = 0
        self.chat_history = []  # list of (role, text)
        self.spinner_timer: Timer | None = None

    def compose(self) -> ComposeResult:
        # yield Header()
        
        with Center(id="loading-container"):
            yield Static("⏳ Loading model… please wait.", id="loading-text")
        
        self.chat_area = TextArea(read_only=True, id="chat-area")
        yield self.chat_area
        
        with Horizontal(id="input-container"):
            # Status icon with Braille spinner
            self.status_icon = Static("✎", id="status-icon", classes="ready")
            yield self.status_icon
            
            self.input = Input(placeholder="Type your message…", id="input-box", disabled=True)
            yield self.input
        
        yield Footer()

    def on_mount(self) -> None:
        # Start continuous spinner timer
        self.spinner_timer = self.set_interval(0.12, self._update_spinner)  # Slightly faster for smooth Braille
        self.run_worker(self._load_model())

    def _update_spinner(self) -> None:
        # Always rotate the spinner
        self.spinner_index = (self.spinner_index + 1) % len(self.spinner_chars)
        current_spinner = self.spinner_chars[self.spinner_index]
        
        # Update loading text if it exists
        try:
            loading_text = self.query_one("#loading-text")
            if loading_text.display:
                loading_text.update(
                    f"{current_spinner} Loading model… please wait."
                )
        except:
            pass
        
        # Update status icon based on state
        if self.input.disabled:
            if self.query_one("#loading-container").display:
                # Loading model - show spinner with warning color
                self.status_icon.update(current_spinner)
                self.status_icon.remove_class("ready")
                self.status_icon.remove_class("processing")
                self.status_icon.add_class("loading")
            else:
                # Processing prompt - show spinner with primary color
                self.status_icon.update(current_spinner)
                self.status_icon.remove_class("ready")
                self.status_icon.remove_class("loading")
                self.status_icon.add_class("processing")
        else:
            # Ready for input - show feather quill/pen icon
            self.status_icon.update("✎")
            self.status_icon.remove_class("loading")
            self.status_icon.remove_class("processing")
            self.status_icon.add_class("ready")

    def _update_chat_display(self) -> None:
        """Refresh the chat display and scroll to the bottom."""
        display_text = ""
        for role, text in self.chat_history:
            if role == "user":
                display_text += f"You: {text}\n"
            else:
                display_text += f"Assistant: {text}\n"
        self.chat_area.text = display_text

        # Move cursor to the end and scroll to it
        doc = self.chat_area.document
        if doc.line_count > 0:
            last_line = doc.line_count - 1
            last_col = len(doc.lines[last_line]) if doc.lines else 0
            self.chat_area.cursor_location = (last_line, last_col)
            self.chat_area.scroll_to(last_col, last_line)

    async def _load_model(self) -> None:
        try:
            self.backend.load()
        except Exception as e:
            loading_text = self.query_one("#loading-text")
            loading_text.update(f"❌ Failed to load model: {e}")
            return

        # Hide loading container
        self.query_one("#loading-container").display = False
        
        # Show chat area
        self.chat_area.display = True
        self.chat_area.text = "🤖 Assistant ready! Type your message below.\n"
        
        # Enable input - spinner will automatically switch to ready icon
        self.input.disabled = False
        self.input.focus()

    @on(Input.Submitted)
    def on_input_submitted(self, event: Input.Submitted) -> None:
        user_text = event.value.strip()
        if not user_text or self.input.disabled:
            return

        self.input.value = ""
        self.input.disabled = True
        
        # Spinner will automatically start rotating in _update_spinner

        self.chat_history.append(("user", user_text))
        self._update_chat_display()
        
        self.chat_history.append(("assistant", ""))
        self.run_worker(self._stream_assistant_response(user_text))

    async def _stream_assistant_response(self, user_prompt: str) -> None:
        assistant_reply = ""

        async for token in self.backend.generate_stream(user_prompt):
            assistant_reply += token
            self.chat_history[-1] = ("assistant", assistant_reply)
            self._update_chat_display()

        # Re-enable input - spinner will automatically switch to ready icon
        self.input.disabled = False
        self.input.focus()