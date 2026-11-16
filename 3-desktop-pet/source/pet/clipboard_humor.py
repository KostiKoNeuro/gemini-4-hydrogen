"""Clipboard content classifier and witty octopus reactions.

Pure offline logic classifying copied text into:
- link
- code
- number
- long_text
- short_text (fallback)
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass
from typing import Literal

ClipboardKind = Literal["link", "code", "number", "long_text", "short_text"]


@dataclass(frozen=True)
class ClipboardReaction:
    kind: ClipboardKind
    pose: str
    quip: str
    duration_ms: int = 5200


_SCHEME_URL_RE = re.compile(r"^(?:https?://|ftp://|www\.)\S+$", re.IGNORECASE)
_BARE_DOMAIN_URL_RE = re.compile(
    r"^[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)*\.[a-zA-Z]{2,24}(?:/\S*|\?\S*)?$",
    re.IGNORECASE,
)

# Matches numbers like 42, -3.14159, 1,234,567.89, $99.95, 42%, 0xDEADBEEF, 1e-6, +1-555-0199
_NUMBER_RE = re.compile(
    r"^[+-]?(?:"
    r"0x[0-9a-fA-F_]+|"
    r"0b[01_]+|"
    r"[$€£¥₽]?\s*\d{1,3}(?:[,\s]\d{3})+(?:\.\d+)?%?|"
    r"[$€£¥₽]?\s*\d+(?:\.\d+)?(?:[eE][+-]?\d+)?%?"
    r")$"
)

_CODE_PATTERNS = (
    re.compile(r"^\s*(?:def|class|async\s+def|import|from\s+\S+\s+import)\s+\w+", re.M),
    re.compile(r"^\s*(?:function|const|let|var|export|interface|type)\s+\w+", re.M),
    re.compile(r"^\s*(?:public|private|protected|fn|pub\s+fn|struct|impl|enum|package)\s+\w+", re.M),
    re.compile(r"^\s*(?:#include|#define|using\s+namespace|SELECT\s+.+\s+FROM)\b", re.M | re.I),
    re.compile(r"\b(?:for|while|if|elif|switch|match|try|except|catch)\b[^\n]*[:{]", re.M),
    re.compile(r"\b[a-zA-Z_]\w*\.[a-zA-Z_]\w*\([^)]*\)"),
    re.compile(r"=>|->|::|\{\s*\n|\}\s*(?:else|catch|finally)|;\s*$", re.M),
    re.compile(r"<[a-zA-Z][a-zA-Z0-9-]*(?:\s+[^>]*)?>.*</[a-zA-Z][a-zA-Z0-9-]*>", re.S),
)

_LINK_QUIPS = [
    "Ooooh, a shiny link! Let me guess — 37 browser tabs open already?",
    "URL detected! Don't worry, I won't click it... unless it sells snacks.",
    "Ooh, {host}! Should I bring my tiny snorkels before we dive in?",
    "A fresh hyperlink! I have 8 arms and zero impulse control around links.",
    "Copied a link! Bookmarking it mentally with three hearts and one brain.",
]

_NUMBER_QUIPS = [
    "Hmm, {sample}... let me count that on my tentacles. Wait—I only have 8!",
    "Big number energy! Is {sample} your FPS, your snack budget, or a bug count?",
    "Mental math mode! Carrying the one across three octopus hearts...",
    "{sample}! Fun fact: that's approximately several star-crackers.",
    "Ooh, numbers! Are we doing taxes or launching a rocket?",
]

_CODE_QUIPS = [
    "Aha! Fresh code! Want me to review it with all eight arms?",
    "Careful—those curly braces look load-bearing. Don't breathe on them!",
    "Wait... is that a missing semicolon or a tiny cry for help?",
    "Code copied! Don't worry, I promise not to refactor it while you're away.",
    "Ooh, syntax! My favorite bedtime reading after Stack Overflow threads.",
]

_LONG_TEXT_QUIPS = [
    "WHOA, {words} words?! Hold on, putting on my tiny reading tentacles...",
    "A whole novel in the clipboard! TL;DR: you owe me a snack.",
    "{chars} characters?! Good thing I have 3 hearts and plenty of patience!",
    "Wait—did you copy an entire essay?! Let me grab a tiny coffee first.",
    "SO MANY WORDS! My eyes just went wide across all eight timezones.",
]

_SHORT_TEXT_QUIPS = [
    "Ooh, '{sample}'! Keeping that safe in my pocket tentacle.",
    "Clipboard snack! '{sample}' looks intriguing.",
    "Noted! My 8 arms are ready whenever you paste that.",
]


def _looks_like_json_or_code(text: str) -> bool:
    stripped = text.strip()
    if (stripped.startswith("{") and stripped.endswith("}")) or (
        stripped.startswith("[") and stripped.endswith("]")
    ):
        if ":" in stripped or '"' in stripped or "'" in stripped or len(stripped.splitlines()) >= 2:
            return True

    hits = sum(1 for pat in _CODE_PATTERNS if pat.search(text))
    if hits >= 2:
        return True
    if hits == 1:
        # Single strong line of code vs casual prose
        lines = text.splitlines()
        if len(lines) <= 6 or any(ch in text for ch in ("{", "}", "=>", "->", "::", "();")):
            return True

    # Multi-line indented block with programming punctuation
    lines = text.splitlines()
    if len(lines) >= 3:
        code_punct = sum(text.count(ch) for ch in ("{", "}", ";", "()", "[]", "==", "!=", ":="))
        if code_punct >= 3:
            return True

    return False


def classify_clipboard(text: str) -> ClipboardKind:
    """Classify clipboard text into link, number, code, long_text, or short_text."""
    stripped = text.strip()
    if not stripped:
        return "short_text"

    # 1. Explicit scheme/www link check
    if "\n" not in stripped and len(stripped) < 2048 and _SCHEME_URL_RE.match(stripped):
        return "link"

    # 2. Number check (before bare-domain or code/long text)
    if "\n" not in stripped and _NUMBER_RE.match(stripped):
        return "number"

    # 3. Bare-domain link check (must have alphabetic TLD)
    if "\n" not in stripped and len(stripped) < 2048 and _BARE_DOMAIN_URL_RE.match(stripped):
        return "link"

    # 3. Code check
    if _looks_like_json_or_code(stripped):
        return "code"

    # 4. Long text check
    words = stripped.split()
    if len(stripped) >= 120 or len(words) >= 22 or len(stripped.splitlines()) >= 4:
        return "long_text"

    return "short_text"


def _extract_host(url_text: str) -> str:
    s = url_text.strip()
    s = re.sub(r"^[a-zA-Z]+://", "", s)
    host = s.split("/", 1)[0].split("?", 1)[0]
    if host.startswith("www."):
        host = host[4:]
    return host[:28] or "that site"


def react_to_clipboard(text: str, rng: random.Random | None = None) -> ClipboardReaction:
    """Build a funny reaction pose + quip for copied clipboard text."""
    r = rng or random
    stripped = text.strip()
    kind = classify_clipboard(stripped)

    if kind == "link":
        host = _extract_host(stripped)
        quip = r.choice(_LINK_QUIPS).format(host=host)
        return ClipboardReaction(kind="link", pose="react_link", quip=quip, duration_ms=5400)

    if kind == "number":
        sample = stripped if len(stripped) <= 18 else stripped[:15] + "..."
        quip = r.choice(_NUMBER_QUIPS).format(sample=sample)
        return ClipboardReaction(kind="number", pose="react_number", quip=quip, duration_ms=5000)

    if kind == "code":
        quip = r.choice(_CODE_QUIPS)
        return ClipboardReaction(kind="code", pose="react_code", quip=quip, duration_ms=5400)

    if kind == "long_text":
        words = len(stripped.split())
        chars = len(stripped)
        quip = r.choice(_LONG_TEXT_QUIPS).format(words=words, chars=chars)
        return ClipboardReaction(kind="long_text", pose="react_longtext", quip=quip, duration_ms=5800)

    sample = stripped if len(stripped) <= 20 else stripped[:17] + "..."
    sample = " ".join(sample.split())
    quip = r.choice(_SHORT_TEXT_QUIPS).format(sample=sample)
    return ClipboardReaction(kind="short_text", pose="idle", quip=quip, duration_ms=3400)
