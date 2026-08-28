"""poc_tag_system.py

Quick manual test harness for systems/tag_system.py.

Usage:
    python poc_tag_system.py
    python poc_tag_system.py --model-path /path/to/other_model.gguf
    python poc_tag_system.py --text "some text to tag" --max-tags 4
"""
import argparse
import asyncio
import sys
from pathlib import Path

# Ensure the project root (parent of this poc/ dir) is on sys.path so
# `systems.*` resolves regardless of the current working directory.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import systems.prompt_processing as prompt_processing
from systems.tag_system import suggest_tags

DEFAULT_MODEL_PATH = "model.gguf"

SAMPLE_TEXTS = [
    (
        "Quarterly earnings beat expectations as the company's cloud "
        "division grew 40% year over year, driven by strong enterprise "
        "demand for AI infrastructure and a new partnership with a major "
        "retailer."
    ),
    (
        "The recipe calls for slow-braising the short ribs in red wine "
        "for three hours, then finishing with a garlic mashed potato "
        "and a red wine reduction sauce."
    ),
]


async def main() -> None:
    parser = argparse.ArgumentParser(description="POC for tag_system.py")
    parser.add_argument(
        "--model-path", type=str, default=DEFAULT_MODEL_PATH,
        help=f"Path to a local GGUF model (default: {DEFAULT_MODEL_PATH}).",
    )
    parser.add_argument(
        "--text", type=str, default=None,
        help="Text to tag. If omitted, runs against built-in samples.",
    )
    parser.add_argument(
        "--max-tags", type=int, default=6,
        help="Max number of tags to request (default: 6).",
    )
    args = parser.parse_args()

    print(f"[poc] Initializing backend with model: {args.model_path}")
    prompt_processing.init(args.model_path)
    print("[poc] Loading model (this may take a while)...")
    prompt_processing.load_model()
    print("[poc] Model loaded.\n")

    texts = [args.text] if args.text else SAMPLE_TEXTS

    for i, text in enumerate(texts, start=1):
        print(f"--- Sample {i} ---")
        print(f"Text: {text[:100]}{'...' if len(text) > 100 else ''}")
        tags = await suggest_tags(text, max_tags=args.max_tags)
        print(f"Tags: {tags}\n")

    prompt_processing.interrupt()


if __name__ == "__main__":
    asyncio.run(main())