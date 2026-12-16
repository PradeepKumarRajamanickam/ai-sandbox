from __future__ import annotations

from poc_logging import hdr, log
from poc_types import ResolveTrace


def render_graph(trace: ResolveTrace) -> None:
    hdr("RESOLVED GRAPH")

    log("pop order (as generated):")
    if not trace.pop_order:
        log("  (empty)")
    for i, e in enumerate(trace.pop_order, 1):
        log(f"  {i}. {e['name']:<10} ({e['type']}) = {e['expr_raw']!r}")
        log(f"       descr: {e.get('descr') or trace.target_descr}")
        if e["deps"]:
            log("       deps:")
            for d in e["deps"]:
                dd = trace.declared_descr.get(d, "(unresolved)")
                log(f"         - {d}: {dd}")
    log("")

    log("assembly order (reversed):")
    if not trace.assembly_order:
        log("  (empty)")
    for i, e in enumerate(trace.assembly_order, 1):
        log(f"  {i}. {e['name']:<10} ({e['type']}) = {e['expr']}")
        log(f"       descr: {e.get('descr') or trace.target_descr}")
        if e["deps"]:
            log("       deps:")
            for d in e["deps"]:
                dd = trace.declared_descr.get(d, "(unresolved)")
                log(f"         - {d}: {dd}")
    log("")
