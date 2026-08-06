# main.py
import argparse
from pathlib import Path
from helpers.llm_local_backend import LocalLLMBackend
from tui.tui_app import ChatTUI
from constants import (
    CLI_CTX_SIZE_HELP,
    CLI_DESCRIPTION,
    CLI_GPU_LAYERS_HELP,
    CLI_MODEL_HELP,
    CLI_THREADS_HELP,
    DEFAULT_N_CTX,
    DEFAULT_N_GPU_LAYERS,
    DEFAULT_N_THREADS,
    MODEL_FILE_NOT_FOUND_MSG,
    MODEL_LOADED_CLI_MSG,
)


def main():
    parser = argparse.ArgumentParser(description=CLI_DESCRIPTION)
    parser.add_argument(
        "--model",
        type=str,
        required=True,
        help=CLI_MODEL_HELP,
    )
    parser.add_argument(
        "--gpu-layers",
        type=int,
        default=DEFAULT_N_GPU_LAYERS,
        help=CLI_GPU_LAYERS_HELP,
    )
    parser.add_argument(
        "--ctx-size",
        type=int,
        default=DEFAULT_N_CTX,
        help=CLI_CTX_SIZE_HELP,
    )
    parser.add_argument(
        "--threads",
        type=int,
        default=DEFAULT_N_THREADS,
        help=CLI_THREADS_HELP,
    )

    args = parser.parse_args()

    model_path = Path(args.model)
    if not model_path.exists():
        print(MODEL_FILE_NOT_FOUND_MSG.format(path=model_path))
        return
    print(MODEL_LOADED_CLI_MSG.format(path=model_path))
    # Instantiate the backend with the desired settings
    backend = LocalLLMBackend(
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
