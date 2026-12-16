# AI Assistant

Offline LLM chat TUI with optional iGPU acceleration, plus a multi-call code-generation resolver POC.

*Status: hobby / test project.*

## What's in this repo

| Path | Purpose |
|------|---------|
| `main.py` | Chat TUI entry point — load a GGUF model and chat in a terminal UI |
| `systems/prompt_processing.py` | Orchestrates the model singleton, prompt formatting, and token streaming |
| `helpers/llm_local_backend.py` | `LocalLLMBackend` — owns the `llama_cpp.Llama` instance and generation thread |
| `utils/utils_prompt_processing.py` | Pure prompt formatting (`build_prompt`, `get_stop_tokens`) |
| `tui/` | Textual-based chat UI: layout, widgets, key bindings |
| `poc/` | Multi-call resolver harness for code generation (`poc.py --rung ...`) |
| `data/` | Static prompt templates and predefined data |
| `ARCHITECTURE.md` | Folder responsibilities and import-direction rules |
| `models/` | Symlink to sibling `../models` — GGUF weights live here (git-ignored) |

## Prerequisites

This project is built to run inside a [Toolbox](https://containertoolbx.org/) container named `ai-assistant` on Fedora Silverblue:

```bash
toolbox create --container ai-assistant
toolbox enter ai-assistant
cd ~/Projects/ai-assistant
```

Python 3.12 virtualenv at the project root (created with `uv`):

```bash
uv python install 3.12
uv venv --python 3.12 .venv
source .venv/bin/activate
```

Vulkan runtime (required for GPU offload on the Intel iGPU):

```bash
sudo dnf install -y vulkan-loader mesa-vulkan-drivers
```

Install `llama-cpp-python` from the Vulkan prebuilt index:

```bash
uv pip install llama-cpp-python \
  --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/vulkan
```

Verify GPU offload:

```bash
python -c "from llama_cpp import llama_cpp; print(llama_cpp.llama_supports_gpu_offload())"
```

`textual` is also required for the TUI (already in `.venv`): `uv pip install textual`.

## Models

Weights are not in git (`*.gguf` is ignored). Place a GGUF model anywhere and pass its path to `--model`. This checkout symlinks `models -> ../models`, where these GGUFs already exist:

- `bge-small-en-v1.5-q8_0.gguf`
- `gemma-4-E2B-it-assistant.Q4_K_M.gguf`
- `phi-4-mini-instruct-Q4_K_M.gguf`
- `qwen2.5-coder-0.5B-instruct-Q4_K_M.gguf`
- `qwen2.5-coder-1.5b-instruct-q8_0.gguf`
- `qwen2.5-coder-3b-instruct-q4_0.gguf`
- `qwen2.5-coder-7b-instruct-q4_k_m.gguf`
- `qwen3.5-0.8b-q4_k_m.gguf`
- `qwen3.5-4b-super-coder-q4_0.gguf`

## Run the chat TUI

From the project root:

```bash
source .venv/bin/activate
python main.py --model models/qwen2.5-coder-0.5B-instruct-Q4_K_M.gguf
```

CLI flags (`main.py`):

| Flag | Default | Meaning |
|------|---------|---------|
| `--model` | (required) | Path to the GGUF model file |
| `--gpu-layers` | `-1` | Layers offloaded to GPU; `-1` = all, `0` = CPU only |
| `--ctx-size` | `4096` | Context window size |
| `--threads` | `4` | CPU threads for inference |

The model loads lazily when the TUI starts (loading spinner). Once ready:

- Type a message and press Enter to chat.
- `Esc` — stop an in-flight generation.
- `Ctrl+L` — clear context and on-screen transcript.

## Run the POC

The POC is a separate harness in `poc/`, run from that directory:

```bash
cd poc
python poc.py --model ../model.gguf --rung 1
python poc.py --model ../model.gguf --rung all
python poc.py --model ../model.gguf --rung 3 --verbose
```

Flags: `--model` (required), `--n-ctx` (2048), `--n-gpu-layers` (-1), `--temperature` (0.1), `--max-lines` (30), `--rung` (`1..18` or `all`), `--verbose`. Exit status is non-zero when a rung fails its cases.

## Project conventions (see `ARCHITECTURE.md`)

Import direction is one-way:

```
tui/  ──▶  systems/  ──▶  utils/
                        ╲─▶  helpers/
```

- `main.py`: parse args → `systems.prompt_processing.init(...)` → run TUI.
- `tui/` talks only to `systems/`; `systems/` coordinates `utils/` (stateless) and `helpers/` (stateful resources).
- `models/` symlink points at `../models`, so run `main.py` from the repo root for relative `--model` paths to resolve.

## Troubleshooting

- `❌ Model file not found` — `--model` points at a non-existent path; check `ls models/` and run from the repo root.
- Model fails to load on GPU — ensure `vulkan-loader` and `mesa-vulkan-drivers` are installed; check `llama_cpp.llama_supports_gpu_offload()` returns `True`.
- To rebuild `llama-cpp-python` from source with Vulkan: `./build_llama_cpp_python_with_vulken.sh` (needs gcc, cmake, vulkan devel, scikit-build-core).
