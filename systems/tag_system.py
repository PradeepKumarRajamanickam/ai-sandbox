# systems/tag_system.py
"""Tag suggestion module. Given a piece of text, asks the model (via
systems/prompt_processing.py) to suggest a short list of high-level tags.

Uses temperature=0 so tag suggestions are deterministic — same input text
should always yield the same tags. Owns no state of its own; it just wraps
prompt_processing.send_message() with a tag-specific prompt and parses the
streamed response into a clean list of strings.
"""
from typing import List

from systems.prompt_processing import send_message

# Deterministic: tags should be reproducible for the same input.
TAG_TEMPERATURE = 0.0

# Cap on how many tags we ask the model for. Keeps things "high level"
# rather than an exhaustive keyword dump.
MAX_TAGS = 6

_TAG_PROMPT_TEMPLATE = """You are a tagging assistant. Read the text below and \
suggest up to {max_tags} short, high-level tags that describe its main \
topics or themes.

Rules:
- Respond with ONLY a comma-separated list of tags, nothing else.
- Each tag should be 1-3 words, lowercase, no punctuation.
- If a tag has more than one word, join the words with underscores \
(e.g. "word1_word2_word3") instead of spaces.
- Do not include numbering, bullets, or explanations.
- Order tags from most to least relevant.

Text:
\"\"\"
{text}
\"\"\"

Tags:"""


def _build_tag_prompt(text: str, max_tags: int) -> str:
    return _TAG_PROMPT_TEMPLATE.format(max_tags=max_tags, text=text.strip())


def _parse_tags(raw: str, max_tags: int) -> List[str]:
    """Turn the model's raw comma-separated response into a clean list."""
    tags: List[str] = []
    for chunk in raw.replace("\n", ",").split(","):
        tag = chunk.strip().strip(".").lower()
        # Normalize multi-word tags to word1_word2_word3 form, in case the
        # model used spaces or hyphens instead of underscores.
        tag = "_".join(tag.replace("-", " ").split())
        if not tag:
            continue
        if tag not in tags:
            tags.append(tag)
        if len(tags) >= max_tags:
            break
    return tags


async def suggest_tags(text: str, max_tags: int = MAX_TAGS) -> List[str]:
    """Return a deterministic list of up to `max_tags` high-level tags for
    `text`. Requires systems.prompt_processing.init()/load_model() to have
    already been called, same as any other send_message() caller.
    """
    if not text or not text.strip():
        return []

    prompt = _build_tag_prompt(text, max_tags)

    raw_response = ""
    async for token in send_message(prompt, temperature=TAG_TEMPERATURE):
        raw_response += token

    return _parse_tags(raw_response, max_tags)