"""Turns raw text into chunks that a speech model reads well."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

SENTENCE_GAP = 0.22
CLAUSE_GAP = 0.08

ABBREVIATIONS = {
    "mr", "mrs", "ms", "dr", "prof", "sr", "jr", "st", "vs", "etc", "e.g", "i.e", "no", "fig",
    "inc", "ltd", "co", "corp", "dept", "est", "gen", "gov", "capt", "sgt", "lt", "col", "rev",
    "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec", "approx",
}  # fmt: skip

QUOTES = str.maketrans(
    {"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u00a0": " ", "\u2026": "..."}
)
CLOSERS = "\"')]}»”’"
WIDE_END = "。！？｡"
# A sentence end needs following whitespace, so "3.14" and "example.com" stay whole.
SENTENCE_END = re.compile(rf"[.!?।]+[{re.escape(CLOSERS)}]*(?=\s)|[{WIDE_END}]+[」』”’]*")
CLAUSE_END = re.compile(r"[,;:]+(?=\s)|\s[-–—]\s|—|[、，；：]")


@dataclass(frozen=True, slots=True)
class Chunk:
    text: str
    pause: float  # Silence after this chunk, in seconds.


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFC", text).translate(QUOTES)
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\t", " ")
    # Markdown links would otherwise be read as pronunciation markup.
    text = re.sub(r"!?\[([^\]\n]*)\]\([^)\n]*\)", r"\1", text)
    text = re.sub(r"^\s{0,3}#{1,6}\s+", "", text, flags=re.M)
    text = re.sub(r"(\*\*|__|`)", "", text)
    text = "".join(
        c for c in text if c == "\n" or unicodedata.category(c) not in ("Cc", "Cs", "Co")
    )
    return re.sub(r"[ ]{2,}", " ", text)


def has_speech(text: str) -> bool:
    return any(c.isalnum() for c in text)


def apply_dictionary(text: str, entries: dict[str, str], phonemes: bool) -> str:
    """Replace whole words. A value like /vɔɪsˈi/ is phonetic, anything else is a respelling."""
    usable = {
        term.lower(): value
        for term, value in entries.items()
        if phonemes or not (value.startswith("/") and value.endswith("/"))
    }
    if not usable:
        return text
    terms = "|".join(re.escape(term) for term in sorted(usable, key=len, reverse=True))

    def swap(match: re.Match) -> str:
        value = usable[match.group(0).lower()]
        return f"[{match.group(0)}]({value})" if value.startswith("/") else value

    return re.sub(rf"(?<!\w)(?:{terms})(?!\w)", swap, text, flags=re.I)


def _is_abbreviation(text: str, end: int) -> bool:
    if text[end - 1] != "." or text[end - 2 : end] == "..":
        return False
    word = re.search(r"([\w.]+)\.$", text[:end])
    if not word:
        return False
    token = word.group(1).lower()
    return token in ABBREVIATIONS or bool(re.fullmatch(r"[a-z](\.[a-z])*", token) and token != "i")


def split_sentences(text: str) -> tuple[list[str], str]:
    """Return complete sentences and the unfinished remainder."""
    sentences, start = [], 0
    for match in SENTENCE_END.finditer(text):
        if _is_abbreviation(text, match.end()):
            continue
        sentences.append(text[start : match.end()].strip())
        start = match.end()
    return [s for s in sentences if s], text[start:]


def _hard_split(text: str, limit: int) -> list[str]:
    """Split an oversized sentence at clauses, then at spaces, then anywhere."""
    pieces = []
    while len(text) > limit:
        window = text[:limit]
        cuts = [m.end() for m in CLAUSE_END.finditer(text, 0, limit) if m.end() >= limit // 3]
        cut = cuts[-1] if cuts else window.rfind(" ")
        if cut <= 0:
            cut = limit
        # Never cut inside pronunciation markup.
        for markup in re.finditer(r"\[[^\]]*\]\([^)]*\)", text):
            if markup.start() < cut < markup.end():
                cut = markup.start() or markup.end()
        pieces.append(text[:cut].strip())
        text = text[cut:].strip()
    return [p for p in [*pieces, text] if p]


def chunk_text(text: str, target: int, limit: int, paragraph_pause: float) -> list[Chunk]:
    chunks: list[Chunk] = []
    for paragraph in re.split(r"\n+", text):
        paragraph = paragraph.strip()
        if not has_speech(paragraph):
            continue
        sentences, rest = split_sentences(paragraph)
        if rest.strip():
            sentences.append(rest.strip())
        group = ""
        parts: list[Chunk] = []
        for sentence in sentences:
            joined = f"{group} {sentence}".strip()
            if group and len(joined) > target:
                parts.append(Chunk(group, SENTENCE_GAP))
                joined = sentence
            if len(joined) > limit:
                *first, last = _hard_split(joined, limit)
                parts += [Chunk(piece, CLAUSE_GAP) for piece in first]
                joined = last
            group = joined
        if group:
            parts.append(Chunk(group, SENTENCE_GAP))
        parts = [p for p in parts if has_speech(p.text)]
        if parts:
            parts[-1] = Chunk(parts[-1].text, paragraph_pause)
            chunks += parts
    if chunks:
        chunks[-1] = Chunk(chunks[-1].text, 0.0)
    return chunks


class StreamChunker:
    """Splits text that arrives a few letters at a time, as a language model writes it.

    The first chunk may end at a comma, so speech starts sooner. Later ones wait for a full
    sentence, because audio is already playing by then.
    """

    def __init__(self, limit: int, first_min: int = 24, first_limit: int = 90) -> None:
        self.limit = limit
        self.first_min = min(first_min, limit)
        self.first_limit = min(first_limit, limit)
        self.buffer = ""
        self.started = False

    def feed(self, text: str) -> list[Chunk]:
        self.buffer += text
        return self._take()

    def _take(self) -> list[Chunk]:
        out: list[Chunk] = []
        sentences, rest = split_sentences(self.buffer)
        for sentence in sentences:
            out += self._emit(sentence, SENTENCE_GAP)
        self.buffer = rest
        if not self.started:
            for match in CLAUSE_END.finditer(self.buffer):
                if match.end() >= self.first_min:
                    out += self._emit(self.buffer[: match.end()], CLAUSE_GAP)
                    self.buffer = self.buffer[match.end() :]
                    break
        limit = self.limit if self.started else self.first_limit
        if len(self.buffer) > limit:
            *ready, self.buffer = _hard_split(self.buffer, limit)
            for piece in ready:
                out += self._emit(piece, CLAUSE_GAP)
            self.buffer += " " if self.buffer and not self.buffer.endswith(" ") else ""
        return out

    def _emit(self, text: str, pause: float) -> list[Chunk]:
        pieces = [p for p in _hard_split(text.strip(), self.limit) if has_speech(p)]
        if pieces:
            self.started = True
        return [Chunk(p, pause) for p in pieces]

    def looks_finished(self) -> bool:
        """True when the waiting text already ends like a sentence."""
        return bool(re.search(rf"[.!?।{WIDE_END}][{re.escape(CLOSERS)}]*\s*$", self.buffer))

    def flush(self) -> list[Chunk]:
        out = self._emit(self.buffer, SENTENCE_GAP)
        self.buffer = ""
        return out
