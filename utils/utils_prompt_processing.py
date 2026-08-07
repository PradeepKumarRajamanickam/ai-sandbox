# utils/utils_prompt_processing.py
"""Pure prompt-formatting helpers. No state, no backend reference.

Everything here is a stateless string transformation (prompt in, prompt
out) so it stays plain functions — utils/ is stateless by convention.
Anything that needs to *own* a backend instance or coordinate a
generation lifecycle belongs in systems/prompt_processing.py instead.
"""
from typing import List

from constants import PROMPT_STOP_TOKENS, PROMPT_TEMPLATE


def build_prompt(user_prompt: str) -> str:
    """Wrap a raw user message in the model's chat template."""
    return PROMPT_TEMPLATE.format(prompt=user_prompt)


def get_stop_tokens() -> List[str]:
    """Stop sequences that should terminate generation for this template."""
    return list(PROMPT_STOP_TOKENS)
