# main.py
import argparse
from pathlib import Path
from system.llm_backend import LLMBackend
from tui.tui_app import ChatTUI

def main():
    parser = argparse.ArgumentParser(
        description="Offline LLM TUI with optional iGPU acceleration."
    )
    parser.add_argument(
        "--model",
        type=str,
        required=True,
        help="Path to the GGUF model file.",
    )
    parser.add_argument(
        "--gpu-layers",
        type=int,
        default=-1,
        help="Number of layers to offload to GPU. -1 = all, 0 = CPU only.",
    )
    parser.add_argument(
        "--ctx-size",
        type=int,
        default=4096,
        help="Context window size.",
    )
    parser.add_argument(
        "--threads",
        type=int,
        default=4,
        help="Number of CPU threads to use.",
    )

    args = parser.parse_args()

    model_path = Path(args.model)
    if not model_path.exists():
        print(f"❌ Model file not found: {model_path}")
        return
    print(f"Model loaded successfully: {model_path}")
    # Instantiate the backend with the desired settings
    backend = LLMBackend(
        model_path=str(model_path),
        n_ctx=args.ctx_size,
        n_gpu_layers=args.gpu_layers,
        n_threads=args.threads,
        verbose=False,
    )

    # Run the UI
    app = ChatTUI(backend)
    app.run()


if __name__ == "__main__":
    main()
