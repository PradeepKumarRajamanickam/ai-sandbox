# constants.py
"""Central home for magic strings/values shared across the TUI + backend.

Keeping these in one place means renaming a widget id, tweaking a status
label, or adjusting a model default only requires touching this file.
"""

# --- Widget / DOM ids -------------------------------------------------
CHAT_AREA_ID = "chat-area"
INPUT_CONTAINER_ID = "input-container"
INPUT_BOX_ID = "input-box"
STATUS_ICON_ID = "status-icon"
LOADING_CONTAINER_ID = "loading-container"
LOADING_TEXT_ID = "loading-text"
ERROR_TEXT_ID = "error-text"

# --- Status icon states / CSS classes ----------------------------------
STATE_READY = "ready"
STATE_LOADING = "loading"
STATE_PROCESSING = "processing"
VALID_STATUS_STATES = (STATE_READY, STATE_LOADING, STATE_PROCESSING)

STATUS_SPINNER_CHARS = ["⣾", "⣽", "⣻", "⢿", "⡿", "⣟", "⣯", "⣷"]
STATUS_READY_GLYPH = "✎"
STATUS_SPINNER_INTERVAL_SECS = 0.12

# --- Chat roles / labels -------------------------------------------------
ROLE_USER = "user"
ROLE_ASSISTANT = "assistant"

ROLE_LABELS = {
    ROLE_USER: "You",
    ROLE_ASSISTANT: "Assistant",
}

# --- User-facing copy ----------------------------------------------------
INPUT_PLACEHOLDER = "Type your message…"
LOADING_MESSAGE = "⏳ Loading model… please wait."
READY_BANNER = "🤖 Assistant ready! Type your message below."
MODEL_LOAD_FAILED_MSG = "❌ Failed to load model: {error}"
MODEL_FILE_NOT_FOUND_MSG = "❌ Model file not found: {path}"
MODEL_LOADED_CLI_MSG = "Model loaded successfully: {path}"
MODEL_LOADED_BACKEND_MSG = "✅ Model loaded: {path}"
GPU_LAYERS_LOG_MSG = "   GPU layers: {gpu_layers}"
INTERRUPTED_SUFFIX = "\n\n_[interrupted]_"
CONTEXT_CLEARED_BANNER = "🧹 Context cleared. Type your message below."

# --- LLM prompt template ---------------------------------------------
PROMPT_USER_TAG = "<|user|>"
PROMPT_ASSISTANT_TAG = "<|assistant|>"
PROMPT_TEMPLATE = f"{PROMPT_USER_TAG}\n{{prompt}}\n{PROMPT_ASSISTANT_TAG}\n"
PROMPT_STOP_TOKENS = [PROMPT_USER_TAG, PROMPT_ASSISTANT_TAG]

# --- LLM backend defaults ---------------------------------------------
DEFAULT_N_CTX = 4096
DEFAULT_N_GPU_LAYERS = -1  # -1 = all layers to GPU, 0 = CPU only
DEFAULT_N_THREADS = 4
DEFAULT_VERBOSE = False
DEFAULT_MAX_TOKENS = 512
DEFAULT_TEMPERATURE = 0.7

TOKEN_QUEUE_POLL_TIMEOUT_SECS = 0.05
TOKEN_QUEUE_IDLE_SLEEP_SECS = 0.01
ERROR_TOKEN_TEMPLATE = "[ERROR: {error}]"

# --- CLI (argparse) copy -----------------------------------------------
CLI_DESCRIPTION = "Offline LLM TUI with optional iGPU acceleration."
CLI_MODEL_HELP = "Path to the GGUF model file."
CLI_GPU_LAYERS_HELP = "Number of layers to offload to GPU. -1 = all, 0 = CPU only."
CLI_CTX_SIZE_HELP = "Context window size."
CLI_THREADS_HELP = "Number of CPU threads to use."
