"""Unicode sentence ranges, protected text, and reviewable document edits."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field, replace
from difflib import SequenceMatcher

from .languages import DEFAULT_PROOFREADING_LANGUAGE, is_french

_CLOSERS = r"[\"'»”’)\]」』）】》]"
_SENTENCE_END = re.compile(
    rf"[.!?…؟]+(?:[^\S\r\n]*{_CLOSERS})*(?=\s|$)"
    rf"|[。！？｡।॥۔؟]+{_CLOSERS}*"
)
_FRENCH_ABBREVIATION = re.compile(r"(?<!\w)(?:p|pp|ex|cf|m|mme|mlle|dr|pr)\.$", re.IGNORECASE)
_ABBREVIATION = re.compile(r"(?<!\w)(?:p|pp|cf|mr|mrs|ms|dr|prof|vs|e\.g|i\.e)\.$", re.IGNORECASE)
_LINE_ENDINGS = "\r\n\v\f\x1c\x1d\x1e\x85\u2028\u2029"
_MARKER_PREFIX = "[[TAHSIN_ARABIC_"
_JOINERS = "\u200c\u200d"
_DIFF_COMPARISON_BUDGET = 1_000_000


class ReviewError(ValueError):
    """The correction cannot be matched safely to the current sentence."""


@dataclass(frozen=True, slots=True)
class Patch:
    start: int
    end: int
    original: str
    replacement: str

    @property
    def kind(self) -> str:
        if self.start == self.end:
            return "insert"
        if not self.replacement:
            return "delete"
        return "replace"

    @property
    def delta(self) -> int:
        return len(self.replacement) - (self.end - self.start)

    def shifted(self, offset: int) -> Patch:
        return replace(self, start=self.start + offset, end=self.end + offset)


@dataclass(slots=True)
class ReviewSentence:
    index: int
    line: int
    start: int
    text: str
    patches: tuple[Patch, ...] = ()
    protect_arabic: bool = field(default=True, kw_only=True, repr=False)

    @property
    def end(self) -> int:
        return self.start + len(self.text)

    @property
    def eligible(self) -> bool:
        return any(
            char.isalpha() and not (self.protect_arabic and _is_arabic(char))
            for char in self.text
        )


@dataclass(frozen=True, slots=True)
class _ProtectedSpan:
    start: int
    end: int
    marker: str


@dataclass(frozen=True, slots=True)
class PreparedSentence:
    text: str
    previous: str | None
    _source: str = field(repr=False)
    _index: int = field(repr=False)
    _document: object = field(repr=False)
    _prefix: str = field(repr=False)
    _spans: tuple[_ProtectedSpan, ...] = field(repr=False)


def _sentence_ranges(line: str, abbreviation: re.Pattern[str]):
    start = 0
    for ending in _SENTENCE_END.finditer(line):
        end = ending.end()
        if abbreviation.search(line, start, end):
            continue
        yield start, end
        start = end
    yield start, len(line)


def _sentences(text: str, *, protect_arabic: bool, language: str) -> list[ReviewSentence]:
    sentences = []
    offset = 0
    abbreviation = _FRENCH_ABBREVIATION if is_french(language) else _ABBREVIATION
    for number, line in enumerate(text.splitlines(keepends=True), start=1):
        for start, end in _sentence_ranges(line.rstrip(_LINE_ENDINGS), abbreviation):
            part = line[start:end]
            sentence = part.strip()
            if sentence:
                start += len(part) - len(part.lstrip())
                sentences.append(ReviewSentence(
                    len(sentences), number, offset + start, sentence, protect_arabic=protect_arabic
                ))
        offset += len(line)
    return sentences


def _is_arabic(char: str) -> bool:
    codepoint = ord(char)
    return (
        0x0600 <= codepoint <= 0x06FF
        or char in "\ufd3e\ufd3f"
        or unicodedata.name(char, "").startswith("ARABIC ")
    )


def _arabic_ranges(text: str):
    start = None
    end = 0
    for index, char in enumerate(text):
        if _is_arabic(char):
            if start is None:
                start = index
            end = index + 1
        elif start is not None:
            if index == end and (char in _JOINERS or unicodedata.category(char).startswith("M")):
                end = index + 1
            elif not char.isspace():
                yield start, end
                start = None
    if start is not None:
        yield start, end


def _mask(text: str, prefix: str) -> tuple[str, tuple[_ProtectedSpan, ...]]:
    spans = tuple(
        _ProtectedSpan(start, end, f"{prefix}{number}]]")
        for number, (start, end) in enumerate(_arabic_ranges(text), start=1)
    )
    parts = []
    offset = 0
    for span in spans:
        parts.extend((text[offset : span.start], span.marker))
        offset = span.end
    parts.append(text[offset:])
    return "".join(parts), spans


def _gap_patches(start: int, original: str, corrected: str):
    if original == corrected:
        return

    if len(original) * len(corrected) > _DIFF_COMPARISON_BUDGET:
        # Preserve the surrounding text without comparing every pair of characters.
        shared_limit = min(len(original), len(corrected))
        prefix = 0
        while prefix < shared_limit and original[prefix] == corrected[prefix]:
            prefix += 1
        suffix = 0
        while prefix + suffix < shared_limit and original[-1 - suffix] == corrected[-1 - suffix]:
            suffix += 1
        start += prefix
        original = original[prefix : len(original) - suffix]
        corrected = corrected[prefix : len(corrected) - suffix]

    if not original or not corrected or len(original) * len(corrected) > _DIFF_COMPARISON_BUDGET:
        yield Patch(start, start + len(original), original, corrected)
        return

    matcher = SequenceMatcher(None, original, corrected, autojunk=False)
    for kind, a, b, c, d in matcher.get_opcodes():
        if kind != "equal":
            yield Patch(start + a, start + b, original[a:b], corrected[c:d])


def _response_gaps(prepared: PreparedSentence, result: str):
    if not result or len(result.splitlines()) != 1:
        raise ReviewError("The provider must return one non-empty corrected sentence.")

    original_start = 0
    result_start = 0
    for span in prepared._spans:
        marker_start = result.find(span.marker, result_start)
        if marker_start == -1:
            raise ReviewError("The provider changed or reordered protected Arabic text. Try again.")
        yield original_start, span.start, result[result_start:marker_start]
        original_start = span.end
        result_start = marker_start + len(span.marker)
    yield original_start, len(prepared._source), result[result_start:]


def _correction_patches(
    prepared: PreparedSentence, result: str, *, protect_arabic: bool
) -> tuple[Patch, ...]:
    patches = []
    for start, end, corrected in _response_gaps(prepared, result.strip()):
        if prepared._prefix in corrected or (protect_arabic and any(map(_is_arabic, corrected))):
            raise ReviewError("The provider added unexpected Arabic text or markers. Try again.")
        patches.extend(_gap_patches(start, prepared._source[start:end], corrected))
    return tuple(patches)


class ReviewDocument:
    """Track accepted edits while keeping other suggestions aligned with the text."""

    def __init__(
        self, text: str, *, protect_arabic: bool = True, language: str = DEFAULT_PROOFREADING_LANGUAGE
    ):
        self.text = text
        self.sentences = _sentences(text, protect_arabic=protect_arabic, language=language)
        self._identity = object()

    def prepare(self, index: int) -> PreparedSentence:
        sentence = self.sentences[index]
        previous = None
        if index > 0 and self.sentences[index - 1].line == sentence.line:
            previous = self.sentences[index - 1].text

        prefix = _MARKER_PREFIX
        while prefix in sentence.text or prefix in (previous or ""):
            prefix += "_"
        text, spans = sentence.text, ()
        if sentence.protect_arabic:
            text, spans = _mask(text, prefix)
            if previous is not None:
                previous = _mask(previous, f"{prefix}PREVIOUS_")[0]
        return PreparedSentence(text, previous, sentence.text, index, self._identity, prefix, spans)

    def set_suggestions(
        self, index: int, prepared: PreparedSentence, result: str
    ) -> tuple[Patch, ...]:
        sentence = self.sentences[index]
        if (
            prepared._document is not self._identity
            or prepared._index != index
            or prepared._source != sentence.text
            or self.text[sentence.start : sentence.end] != sentence.text
        ):
            raise ReviewError("The sentence changed since it was sent for correction.")

        sentence.patches = _correction_patches(
            prepared, result, protect_arabic=sentence.protect_arabic
        )
        return sentence.patches

    def accept(self, index: int, patch: Patch | None = None) -> tuple[Patch, ...]:
        """Accept changes and return their old document offsets in descending order."""
        sentence = self.sentences[index]
        if self.text[sentence.start : sentence.end] != sentence.text:
            raise ReviewError("The sentence changed before the suggestions were applied.")
        if patch is not None and patch not in sentence.patches:
            raise ReviewError("This suggestion is no longer available.")

        selected = sentence.patches if patch is None else (patch,)
        if not selected:
            return ()
        absolute = tuple(change.shifted(sentence.start) for change in reversed(selected))
        updated_text = sentence.text
        for change in reversed(selected):
            if updated_text[change.start : change.end] != change.original:
                raise ReviewError("A suggestion no longer matches the sentence.")
            updated_text = updated_text[: change.start] + change.replacement + updated_text[change.end :]

        self.text = self.text[: sentence.start] + updated_text + self.text[sentence.end :]
        for following in self.sentences[index + 1 :]:
            following.start += len(updated_text) - len(sentence.text)
        sentence.text = updated_text
        if patch is None:
            sentence.patches = ()
        else:
            sentence.patches = tuple(
                change.shifted(patch.delta) if change.start >= patch.end else change
                for change in sentence.patches
                if change != patch
            )
        return absolute
