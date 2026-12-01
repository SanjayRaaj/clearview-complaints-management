"""Server-side text sanitiser for reviewer input (letters, reasons). Output is plain text only.

Stored text is never HTML: tags, script/style blocks, stray angle brackets and control characters are
removed. The frontend renders it as a text node. Defence in depth, not a replacement for output encoding.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Final

_BLOCKS: Final[re.Pattern[str]] = re.compile(
    r"<\s*(script|style)\b.*?<\s*/\s*\1\s*>", re.IGNORECASE | re.DOTALL
)
_TAG: Final[re.Pattern[str]] = re.compile(r"<[^>]*>")
_ANGLE: Final[re.Pattern[str]] = re.compile(r"[<>]")
_CONTROL: Final[re.Pattern[str]] = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def sanitise_text(value: str, *, max_len: int) -> str:
    text = unicodedata.normalize("NFC", value)
    text = _BLOCKS.sub("", text)
    text = _TAG.sub("", text)
    text = _ANGLE.sub("", text)
    text = _CONTROL.sub("", text)
    return text.strip()[:max_len]
