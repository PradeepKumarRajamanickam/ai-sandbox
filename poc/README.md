# POC dev setup

The project root is the parent of this folder. The host is Fedora Silverblue, so the toolchain lives in a [Toolbox](https://containertoolbx.org/) container named `ai-assistant`, not on the host. Home is mounted into the container, which is why the repo, the virtualenv, and `uv` are the same paths inside and outside it.

## 1. Enter the container

From the host:

```bash
toolbox create --container ai-assistant
toolbox enter ai-assistant
```

`toolbox create` is a no-op when the container already exists. The image is `registry.fedoraproject.org/fedora-toolbox:44`, matching the host. Every command below runs inside the container, from the project root (`~/Projects/ai-assistant`).

GPU access is the container's `/dev/dri` (Intel Iris Xe on this machine). `llama.cpp` picks it up through Vulkan; no extra device flag is required.

## 2. Compiler and Vulkan packages

`llama-cpp-python` is built from source so GGML links against Vulkan. Install the build dependencies once:

```bash
sudo dnf install -y \
    gcc gcc-c++ make cmake \
    mesa-vulkan-drivers vulkan-loader-devel vulkan-devel \
    glslc glslang spirv-headers-devel spirv-tools-devel
```

## 3. Python 3.12 virtualenv

The container's system Python is 3.14. The project venv is CPython 3.12, installed and created with [uv](https://docs.astral.sh/uv/) (`~/.local/bin/uv`):

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
export PATH="$HOME/.local/bin:$PATH"

uv python install 3.12
uv venv --python 3.12 .venv
source .venv/bin/activate
```

`.venv` stays at the project root. This POC and the chat TUI in the parent tree both use it.

## 4. Build llama-cpp-python with Vulkan

From the project root, with `.venv` already activated (the script activates it again if you forget):

```bash
./build_llama_cpp_python_with_vulken.sh
```

The script installs `scikit-build-core` and `pathspec`, then force-reinstalls `llama-cpp-python` with `CMAKE_ARGS="-DGGML_VULKAN=on"`. On success it prints `Vulkan Active: True`.

A manual check from the same venv:

```bash
python -c "from llama_cpp import llama_cpp; print(llama_cpp.llama_supports_gpu_offload())"
```

Loading a model also logs the Vulkan device, for example `Intel(R) Iris(R) Xe Graphics`.

## 5. Model file

Weights are not in git (`*.gguf` is ignored). Put a GGUF anywhere and pass its path to `--model`. Files already used from this repo:

| Path (from project root) | Notes |
|---|---|
| `model.gguf` | default local model |
| `Qwen3.5-0.8B-GGUF/model.gguf` | small Qwen 3.5 |
| `qwen3.5-4B-super-coder.Q4_0/model.gguf` | 4B coder quant |

## 6. Run the POC

Imports are flat, so run `poc.py` from this directory:

```bash
cd poc
python poc.py --model ../model.gguf --rung 1
```

`--rung` accepts `1`..`18` or `all`. The default is the last rung. Exit status is non-zero when a rung fails its cases.

```bash
python poc.py --model ../model.gguf --rung all
python poc.py --model ../model.gguf --rung 3 --verbose
```

| Flag | Default | Meaning |
|---|---|---|
| `--model` | required | path to the GGUF file |
| `--n-ctx` | `2048` | context window |
| `--n-gpu-layers` | `-1` | layers offloaded to the GPU; `-1` is all, `0` is CPU only |
| `--temperature` | `0.1` | sampling temperature |
| `--max-lines` | `30` | resolution-step cap |
| `--rung` | last rung | one rung, or `all` |
| `--verbose` | off | print prompts and raw replies |

The same container and venv run the chat TUI from the project root:

```bash
python main.py --model model.gguf
```
