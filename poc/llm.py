from __future__ import annotations

import json
import re
import time
from typing import Any

from llama_cpp import Llama

from poc_logging import log, log_error, log_reply, log_timing
from poc_types import StepOutcome

MAX_NEW_INPUTS: int = 3
ASSIGN_RE: re.Pattern[str] = re.compile(r"(?<![=!<>:])=(?!=)")


def load_model(model: str, n_ctx: int, n_gpu_layers: int,
               temperature: float) -> Llama:
    log(f"loading model: {model}")
    log(f"  n_ctx={n_ctx}  n_gpu_layers={n_gpu_layers}  "
        f"temperature={temperature}")
    t0 = time.perf_counter()
    llm = Llama(
        model_path=model,
        n_ctx=n_ctx,
        n_gpu_layers=n_gpu_layers,
        verbose=False,
    )
    elapsed = time.perf_counter() - t0
    log(f"model loaded in {elapsed:.2f}s.")
    log("")
    return llm


def call_llm(llm: Llama, system: str, user: str,
             temperature: float) -> tuple[str, int | None, int | None, float]:
    t0 = time.perf_counter()
    resp: dict[str, Any] = llm.create_chat_completion(
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        temperature=temperature,
    )
    elapsed = time.perf_counter() - t0
    content: str = resp["choices"][0]["message"]["content"]
    usage = resp.get("usage") or {}
    pt = usage.get("prompt_tokens")
    ct = usage.get("completion_tokens")
    return content, pt, ct, elapsed


def extract_json(text: str) -> dict[str, Any] | None:
    start = text.find("{")
    if start == -1:
        return None
    depth = 0
    in_str = False
    esc = False
    for i in range(start, len(text)):
        ch = text[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                block = text[start:i + 1]
                try:
                    obj = json.loads(block)
                except json.JSONDecodeError:
                    return None
                if isinstance(obj, dict):
                    return obj
                return None
    return None


def validate_step(obj: dict[str, Any]) -> tuple[str, list[dict[str, str]]] | None:
    expr = obj.get("expression")
    if not isinstance(expr, str) or not expr.strip():
        return None
    expr = expr.strip()
    if "\n" in expr:
        return None
    if expr.startswith("return "):
        return None
    if ASSIGN_RE.search(expr):
        return None
    new_inputs = obj.get("new_inputs", [])
    if not isinstance(new_inputs, list):
        return None
    if len(new_inputs) > MAX_NEW_INPUTS:
        return None
    cleaned: list[dict[str, str]] = []
    for ni in new_inputs:
        if not isinstance(ni, dict):
            return None
        name = ni.get("var_name")
        typ = ni.get("type")
        descr = ni.get("descr")
        if not all(isinstance(x, str) and x.strip()
                   for x in (name, typ, descr)):
            return None
        cleaned.append({"var_name": name, "type": typ, "descr": descr})
    return expr, cleaned


def get_step(llm: Llama, system: str, user: str, *,
             temperature: float, verbose: bool) -> StepOutcome:
    raw, pt, ct, elapsed = call_llm(llm, system, user, temperature)
    log_timing(elapsed, pt, ct)
    log_reply(raw, verbose)

    obj = extract_json(raw)
    if obj is None:
        log_error("JSON parse failed (no valid {...} found)")
        return StepOutcome(
            ok=False,
            stage="parse",
            reason="could not parse model output",
            elapsed=elapsed,
            prompt_tokens=pt,
            completion_tokens=ct,
        )

    parsed = validate_step(obj)
    if parsed is None:
        log_error("validation failed (expression/new_inputs malformed)")
        return StepOutcome(
            ok=False,
            stage="validate",
            reason="invalid step output",
            elapsed=elapsed,
            prompt_tokens=pt,
            completion_tokens=ct,
        )

    expr, new_inputs = parsed
    return StepOutcome(
        ok=True,
        stage="ok",
        reason="",
        elapsed=elapsed,
        prompt_tokens=pt,
        completion_tokens=ct,
        expr=expr,
        new_inputs=new_inputs,
    )
