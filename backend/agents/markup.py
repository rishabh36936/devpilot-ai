"""Strip model-internal markup (reasoning blocks, raw tool-call blocks) from answer text.

Two entry points share one set of rules:
- strip_markup(text): whole-text cleanup for the final answer.
- MarkupStripper: incremental filter for streamed token chunks, so tags split across chunks are handled.
"""

from __future__ import annotations

import re

# Blocks whose body must be dropped entirely (opening tag .. closing tag).
_BLOCK_NAMES = (
    "think",
    "thinking",
    "reasoning",
    "tool_call",
    "tool_calls",
    "tool_use",
    "function_call",
    "function_calls",
    "function",
    "invoke",
    "parameter",
)
_NAMES_RE = "|".join(_BLOCK_NAMES)
_BLOCK = re.compile(rf"<\s*({_NAMES_RE})\b[^>]*>.*?<\s*/\s*\1\s*>\s*", re.DOTALL | re.IGNORECASE)
# Opening tag with no close (malformed or cut off): drop from the tag to the end.
_OPEN_TO_END = re.compile(rf"<\s*({_NAMES_RE})\b[^>]*>.*\Z", re.DOTALL | re.IGNORECASE)
# Stray closing tags left behind by the above.
_STRAY_CLOSE = re.compile(rf"<\s*/\s*({_NAMES_RE})\s*>\s*", re.IGNORECASE)


def strip_markup(text: str) -> str:
    """Remove reasoning blocks and tool-call markup from a complete answer."""
    if "<" not in text:
        return text
    out = _BLOCK.sub("", text)
    out = _STRAY_CLOSE.sub("", out)
    if "<" in out:
        out = _OPEN_TO_END.sub("", out)
    return out


_OPEN_TAG = re.compile(rf"<\s*({_NAMES_RE})\b[^>]*>", re.IGNORECASE)
_MAX_TAG = 64  # longest tag we are willing to hold back while waiting for its '>'


class MarkupStripper:
    """Incremental version of strip_markup for streamed chunks.

    feed() returns the text that is safe to emit now; text that might be the start of a
    markup tag is held back until it is resolved. flush() returns whatever is still held
    when the stream ends (a held partial tag that never resolved is emitted as plain text).
    """

    def __init__(self) -> None:
        self._pending = ""
        self._closing: str | None = None  # name of the block we are currently skipping
        self._eat_ws = False  # whitespace right after a removed block is dropped, as strip_markup does

    def _text(self, out: list[str], s: str) -> None:
        if self._eat_ws:
            s = s.lstrip()
            if s:
                self._eat_ws = False
        out.append(s)

    def feed(self, chunk: str) -> str:
        self._pending += chunk
        out: list[str] = []
        while self._pending:
            if self._closing is not None:
                close = re.compile(rf"<\s*/\s*{self._closing}\s*>", re.IGNORECASE).search(self._pending)
                if not close:
                    # keep a tail that could be the start of the closing tag
                    keep = self._pending.rfind("<")
                    self._pending = self._pending[keep:] if keep != -1 and len(self._pending) - keep < _MAX_TAG else ""
                    break
                self._pending = self._pending[close.end():]
                self._closing = None
                self._eat_ws = True
                continue
            lt = self._pending.find("<")
            if lt == -1:
                self._text(out, self._pending)
                self._pending = ""
                break
            self._text(out, self._pending[:lt])
            self._pending = self._pending[lt:]
            m = _OPEN_TAG.match(self._pending)
            if m:
                self._closing = re.escape(m.group(1).lower())
                self._pending = self._pending[m.end():]
                continue
            if self._could_be_markup(self._pending):
                break  # hold back until the tag completes or is ruled out
            # plain '<' that is not markup: emit it and continue after it
            self._text(out, "<")
            self._pending = self._pending[1:]
        return "".join(out)

    def flush(self) -> str:
        """End of stream: drop an unfinished markup block, release a held plain-text tail."""
        if self._closing is not None:
            self._pending = ""
            self._closing = None
            return ""
        rest, self._pending = self._pending, ""
        return rest

    @staticmethod
    def _could_be_markup(s: str) -> bool:
        """True if s (starting with '<') is a prefix of a known opening tag still being typed."""
        if len(s) > _MAX_TAG or ">" in s:
            return False
        probe = re.sub(r"\s+", "", s[1:]).lower()
        if probe.startswith("/"):
            return False
        return any(name.startswith(probe) or probe.startswith(name) for name in _BLOCK_NAMES)
