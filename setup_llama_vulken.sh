#!/bin/bash
set -e

echo "=== 1. Installing all Vulkan, C++, and SPIRV compilation dependencies ==="
sudo dnf install -y \
    gcc gcc-c++ make cmake \
    mesa-vulkan-drivers vulkan-loader-devel vulkan-devel \
    glslc glslang spirv-headers-devel spirv-tools-devel

echo "=== 2. Activating Python virtual environment ==="
VENV_PATH=".venv"
if [ -f "$VENV_PATH/bin/activate" ]; then
    source "$VENV_PATH/bin/activate"
else
    echo "Error: Virtual environment not found at $VENV_PATH"
    exit 1
fi

echo "=== 3. Installing Python build requirements inside virtual environment ==="
uv pip install scikit-build-core pathspec

echo "=== 4. Compiling llama-cpp-python with Intel Vulkan iGPU support ==="
CC=gcc CXX=g++ CMAKE_ARGS="-DGGML_VULKAN=on" uv pip install llama-cpp-python --no-cache --no-build-isolation

echo "=== 5. Verifying build output ==="
python -c "from llama_cpp import Llama; print('\n[SUCCESS] Vulkan Active:', Llama.ggml_cpu_has_vulkan())"
