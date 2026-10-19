from __future__ import annotations

from typing import TYPE_CHECKING, Any

from llm import get_step
from names import pick_unique_name
from placeholders import substitute_placeholders
from poc_logging import SEP_STEP, hr, log, log_abort, log_error, log_prompt, log_warn
from poc_types import ResolveTrace, is_collection_type, pick_system_prompt
from user_prompt import build_user_prompt

if TYPE_CHECKING:
    from llama_cpp import Llama


def step_hdr(n: int, var: dict[str, str], params: list[dict[str, str]],
             resolved: dict[str, dict[str, Any]],
             prompt_name: str) -> None:
    hr(SEP_STEP[0])
    log(f"[step {n}] resolve '{var['name']}'  type={var['type']}")
    log(f"         descr: {var['descr']}")
    plist = ", ".join(f"{p['name']}: {p['type']}" for p in params) or "(none)"
    log(f"         known params: {plist}")
    rlist = ", ".join(f"{k}: {v['type']}" for k, v in resolved.items()) or "(none)"
    log(f"         resolved so far: {rlist}")
    log(f"         prompt: {prompt_name}")
    log("")


def resolve_all(llm: Llama, spec: dict[str, Any], *,
                temperature: float, max_lines: int, verbose: bool
                ) -> ResolveTrace | None:
    params: list[dict[str, str]] = spec["params"]  # type: ignore[assignment]
    param_names: set[str] = {p["name"] for p in params}
    used_names: set[str] = set(param_names) | {"result"}

    # canonical name -> descr, for params and every declared new_input.
    declared_descr: dict[str, str] = {p["name"]: p["descr"] for p in params}

    stack: list[dict[str, str]] = [{
        "name": "result",
        "type": spec["return_type"],  # type: ignore[assignment]
        "descr": spec["descr"],       # type: ignore[assignment]
    }]
    resolved: dict[str, dict[str, Any]] = {}
    resolved_order: list[dict[str, Any]] = []
    step_n = 0

    while stack:
        var = stack.pop()
        name = var["name"]

        if name in param_names:
            log(f"[skip] '{name}' is a function param (leaf).")
            continue

        if name in resolved:
            if resolved[name]["type"] == var["type"]:
                log(f"[skip] '{name}' already resolved, type matches.")
                continue
            log_abort(f"'{name}' reused with different type: "
                      f"{resolved[name]['type']} vs {var['type']}")
            return None

        step_n += 1
        system = pick_system_prompt(var["type"])
        prompt_name = ("SYSTEM_PROMPT_COLLECTION"
                       if is_collection_type(var["type"])
                       else "SYSTEM_PROMPT_SCALAR")
        step_hdr(step_n, var, params, resolved, prompt_name)
        user = build_user_prompt(spec, var, params)

        log_prompt("SYSTEM PROMPT", system)
        log_prompt("USER PROMPT", user)
        log("  → asking model...")

        outcome = get_step(
            llm, system, user,
            temperature=temperature, verbose=verbose,
        )
        if not outcome.ok:
            log_abort(outcome.reason)
            return None

        expr_raw, new_inputs = outcome.expr, outcome.new_inputs

        names: list[str] = []
        for i, ni in enumerate(new_inputs):
            sug = ni["var_name"]
            if sug in param_names:
                canonical = sug
                log_warn(f"model listed param '{sug}' in new_inputs; "
                         f"treating as leaf")
            else:
                canonical = pick_unique_name(
                    sug, used_names, f"v{step_n}_{i}"
                )
            names.append(canonical)
            ni["canonical"] = canonical
            # Record the descr the model gave this dep, whether or not it
            # ends up being popped (params skip the pop).
            declared_descr.setdefault(canonical, ni["descr"])

        for ni in new_inputs:
            if (ni["canonical"] == name
                    or ni["descr"].strip() == var["descr"].strip()):
                log_error(f"cycle: step {step_n} declares '{ni['canonical']}' "
                          f"whose descr matches target '{name}'")
                log_abort("self-referential step")
                return None

        expr, err = substitute_placeholders(expr_raw, names)
        if err is not None:
            log_error(err)
            log_abort("bad placeholder reference")
            return None

        log("  parsed expression:")
        log(f"      raw:        {expr_raw}")
        if expr_raw != expr:
            log(f"      substituted: {expr}")
        if new_inputs:
            log(f"  new inputs ({len(new_inputs)}):")
            for i, ni in enumerate(new_inputs):
                leaf = " (param, leaf)" if ni["canonical"] in param_names else ""
                log(f"      ${i} -> {ni['canonical']}  "
                    f"(suggested '{ni['var_name']}', type={ni['type']}){leaf}")
        else:
            log("  new inputs (0):")
        log("")

        resolved[name] = {
            "type": var["type"],
            "descr": var["descr"],
            "expr": expr,
            "expr_raw": expr_raw,
            "deps": list(names),
        }
        resolved_order.append({"name": name, **resolved[name]})

        if len(resolved_order) > max_lines:
            log_abort(f"exceeded max_lines={max_lines}")
            return None

        for i in range(len(new_inputs) - 1, -1, -1):
            ni = new_inputs[i]
            canonical = ni["canonical"]
            if canonical in param_names or canonical in resolved:
                continue
            stack.append({
                "name": canonical,
                "type": ni["type"],
                "descr": ni["descr"],
            })

    assembly_order = list(reversed(resolved_order))
    return ResolveTrace(
        pop_order=resolved_order,
        assembly_order=assembly_order,
        declared_descr=declared_descr,
        target_descr=spec["descr"],
    )
