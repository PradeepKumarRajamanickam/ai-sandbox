from __future__ import annotations

import argparse
import sys

from ladder import LADDER
from llm import load_model
from poc_logging import log
from report import render_summary
from run import run_ladder, run_one


def parse_rung_arg(raw: str) -> int | str:
    if raw.strip().lower() == "all":
        return "all"
    try:
        n = int(raw)
    except ValueError:
        raise SystemExit(
            f"--rung must be an integer in 1..{len(LADDER)} or 'all', "
            f"got {raw!r}"
        )
    if n < 1 or n > len(LADDER):
        raise SystemExit(f"--rung must be in 1..{len(LADDER)}, got {n}")
    return n


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Reverse-resolution codegen POC")
    p.add_argument("--model", required=True, help="path to GGUF model file")
    p.add_argument("--n-ctx", type=int, default=2048)
    p.add_argument("--n-gpu-layers", type=int, default=-1)
    p.add_argument("--temperature", type=float, default=0.1)
    p.add_argument("--max-lines", type=int, default=30)
    p.add_argument("--rung", type=str, default=str(len(LADDER)))
    p.add_argument("--verbose", action="store_true")
    return p.parse_args()


def main() -> None:
    args = parse_args()
    rung_arg = parse_rung_arg(args.rung)

    llm = load_model(
        args.model, args.n_ctx, args.n_gpu_layers, args.temperature,
    )

    if rung_arg == "all":
        results, total_elapsed = run_ladder(
            llm,
            temperature=args.temperature,
            max_lines=args.max_lines,
            verbose=args.verbose,
        )
        render_summary(results)
        passed = sum(1 for r in results if r.ok)
        log("")
        log(f"{passed}/{len(results)} rungs passed")
        log(f"total ladder time: {total_elapsed:.2f}s")
        if passed != len(results):
            sys.exit(1)
    else:
        result = run_one(
            llm, rung_arg,
            temperature=args.temperature,
            max_lines=args.max_lines,
            verbose=args.verbose,
        )
        if not result.ok:
            sys.exit(1)
