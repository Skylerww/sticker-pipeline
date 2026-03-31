from __future__ import annotations

from functools import lru_cache
from importlib.resources import files


@lru_cache(maxsize=None)
def load_prompt_template(name: str) -> str:
    return files("sticker_pipeline.prompts").joinpath(name).read_text(encoding="utf-8")
