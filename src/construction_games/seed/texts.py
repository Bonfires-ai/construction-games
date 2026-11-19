"""The works a seed grammar is cited from, and the exact-match quotation check.

The works are untrusted input: they are read only as data (``pdftotext``, ``zipfile`` plus
``html.parser``, plain UTF-8) and are never copied into the repo.
"""

from __future__ import annotations

import hashlib
import posixpath
import re
import subprocess
import sys
import tomllib
import unicodedata
import zipfile
from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache
from html.parser import HTMLParser
from urllib.parse import unquote
from pathlib import Path

MANIFEST = Path(__file__).with_name("bibliography.toml")
MAX_QUOTE = 300
#: what a work id may be: lowercase letters, digits and hyphens (so a path built from it stays in its directory)
WORK_ID = re.compile(r"[a-z0-9-]+")
_FIELDS = ("id", "title", "path", "sha256", "licence")


class SeedError(ValueError):
    """A work is missing, changed, unreadable, or the manifest is malformed."""


@dataclass(frozen=True)
class Work:
    id: str
    title: str
    path: Path
    sha256: str
    licence: str


def load_bibliography(path: Path | None = None) -> list[Work]:
    """The works of the manifest, in file order."""
    source = path or MANIFEST
    try:
        data = tomllib.loads(source.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as err:
        raise SeedError(f"cannot read manifest {source}: {err}") from err
    works: list[Work] = []
    seen: set[str] = set()
    for row in data.get("work", []):
        for field in _FIELDS:
            if not isinstance(row.get(field), str) or not row[field]:
                raise SeedError(
                    f"manifest entry {row.get('id', '?')!r} lacks field {field!r}"
                )
        if not WORK_ID.fullmatch(row["id"]):
            raise SeedError(
                f"work id {row['id']!r} is not lowercase letters, digits and hyphens"
            )
        if row["id"] in seen:
            raise SeedError(f"duplicate work id {row['id']!r}")
        seen.add(row["id"])
        works.append(
            Work(
                row["id"],
                row["title"],
                Path(row["path"]),
                row["sha256"],
                row["licence"],
            )
        )
    return works


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def load_text(work: Work) -> str:
    """The work's text; refuses a missing file or one whose sha256 differs from the manifest."""
    if not work.path.is_file():
        raise SeedError(f"work {work.id!r}: file missing: {work.path}")
    actual = _sha256(work.path)
    if actual != work.sha256:
        raise SeedError(f"work {work.id!r}: sha256 {actual} differs from the manifest")
    return _extract(str(work.path), actual)


@lru_cache(maxsize=8)
def _extract(path: str, sha: str) -> str:  # sha keys the cache
    suffix = Path(path).suffix.lower()
    if suffix == ".pdf":
        return _pdf_text(path)
    if suffix == ".epub":
        return _epub_text(path)
    if suffix == ".txt":
        return Path(path).read_text(encoding="utf-8", errors="strict")
    raise SeedError(f"unsupported work type: {suffix!r}")


def _pdf_text(path: str) -> str:
    absolute = str(Path(path).resolve())  # never begins with "-", so never an option
    try:
        done = subprocess.run(
            ["pdftotext", "-enc", "UTF-8", absolute, "-"],
            check=True,
            capture_output=True,
            timeout=120,
        )
    except subprocess.TimeoutExpired as err:
        raise SeedError(f"pdftotext timed out on {path}") from err
    except FileNotFoundError as err:
        raise SeedError("pdftotext is not installed") from err
    except subprocess.CalledProcessError as err:
        raise SeedError(f"pdftotext failed on {path}") from err
    return done.stdout.decode("utf-8", errors="strict")


_BLOCKS = frozenset(
    [
        "p",
        "div",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "li",
        "tr",
        "blockquote",
        "section",
        "article",
    ]
)


class _Strip(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("script", "style"):
            self._skip += 1
        elif tag == "br":
            self.parts.append("\n")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "br":
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style") and self._skip:
            self._skip -= 1
        elif tag in _BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.parts.append(data)


class _Opf(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.manifest: dict[str, str] = {}
        self.spine: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        if tag == "item" and a.get("id") and a.get("href"):
            self.manifest[a["id"] or ""] = a["href"] or ""
        elif tag == "itemref" and a.get("idref"):
            self.spine.append(a["idref"] or "")


def _html_to_text(raw: bytes) -> str:
    parser = _Strip()
    parser.feed(raw.decode("utf-8", errors="strict"))
    parser.close()
    return "".join(parser.parts)


def _resolve(base: str, href: str, names: set[str]) -> str:
    """The archive member a spine href names; SeedError if it names none."""
    member = posixpath.normpath(posixpath.join(base, unquote(href.split("#")[0])))
    if member.startswith("../") or member == ".." or member not in names:
        raise SeedError(f"spine item {href!r} names no member of the archive")
    return member


def _spine_members(archive: zipfile.ZipFile) -> list[str]:
    """Members in spine order. Empty only when the package has no spine at all;
    a spine item that cannot be resolved raises SeedError."""
    names = archive.namelist()
    opfs = [n for n in names if n.lower().endswith(".opf")]
    if not opfs:
        return []
    opf = opfs[0]
    parser = _Opf()
    parser.feed(archive.read(opf).decode("utf-8", errors="strict"))
    parser.close()
    base = posixpath.dirname(opf)
    known = set(names)
    members = []
    for idref in parser.spine:
        href = parser.manifest.get(idref)
        if not href:
            raise SeedError(f"spine item {idref!r} has no manifest entry")
        members.append(_resolve(base, href, known))
    return members


def _epub_text(path: str) -> str:
    try:
        with zipfile.ZipFile(path) as archive:
            members = _spine_members(archive) or sorted(
                n
                for n in archive.namelist()
                if n.lower().endswith((".xhtml", ".html", ".htm"))
            )
            return "\n".join(_html_to_text(archive.read(m)) for m in members)
    except (zipfile.BadZipFile, UnicodeDecodeError) as err:
        raise SeedError(f"cannot read epub {path}: {err}") from err


_QUOTES = str.maketrans(
    {
        "\u2018": "'",
        "\u2019": "'",
        "\u201a": "'",
        "\u201b": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u201e": '"',
        "\u201f": '"',
    }
)


@lru_cache(maxsize=1)
def _format_characters() -> dict[int, None]:
    """Every Unicode format character (general category ``Cf``: soft hyphen, zero-width marks, bidirectional controls,
    the byte-order mark, tags …), as a ``str.translate`` table that removes them. Built once."""
    return {
        point: None
        for point in range(sys.maxunicode + 1)
        if unicodedata.category(chr(point)) == "Cf"
    }


_BREAK_DROP = re.compile(r"(?<=\w)-[ \t]*\r?\n[ \t]*(?=\w)")


def squash(s: str) -> str:
    """Normalise for matching: NFKC, straight quotes, no Unicode format characters (category
    ``Cf``: soft hyphens, zero-width marks, bidirectional controls, the byte-order mark), whitespace
    (line breaks included) collapsed. A hyphen at a line break is kept. Case is kept."""
    s = (
        unicodedata.normalize("NFKC", s)
        .translate(_QUOTES)
        .translate(_format_characters())
    )
    return re.sub(r"\s+", " ", s).strip()


def _readings(s: str) -> set[str]:
    """Two readings of a hyphen followed by a line break (a form feed between is not a
    line break, so a word is never joined across a page): the hyphen dropped with the
    break (``exam-\\nple`` becomes ``example``), or kept with the break removed
    (``well-\\nknown`` becomes ``well-known``)."""
    s = (
        unicodedata.normalize("NFKC", s)
        .translate(_QUOTES)
        .translate(_format_characters())
    )
    dropped = _BREAK_DROP.sub("", s)
    kept = _BREAK_DROP.sub("-", s)
    return {squash(dropped), squash(kept), squash(s)}


def verify_quote(text: str, quote: str) -> bool:
    """True when the quotation appears in the text, exactly up to squash; never raises.

    It matches a run of characters, so a quotation may match inside a longer word:
    seed authors should quote whole words, within one page. A quotation must not span
    a page header or page number (the text is not joined across one; that is the safe
    direction). A hyphen at a line break is read both ways, in the text and in the quote.
    """
    if len(quote) > MAX_QUOTE:
        return False
    needles = {n for n in _readings(quote) if n}
    if not needles:
        return False
    haystacks = _haystacks(text)
    return any(n in h for n in needles for h in haystacks)


#: a substantial quotation has, after ``squash``, at least this many characters and this many words
MIN_QUOTE_CHARS = 20
MIN_QUOTE_WORDS = 4
#: and at least this many of its words have at least ``CONTENT_LETTERS`` letters (function words anchor nothing)
MIN_CONTENT_WORDS = 3
CONTENT_LETTERS = 4
#: a text copies a work when it holds this many consecutive words of it
COPY_RUN = 12


@lru_cache(maxsize=8)
def _haystacks(text: str) -> tuple[str, ...]:
    """``_readings(text)`` of a work, prepared once for the few works a run compares against (``verify_quote``,
    ``quote_is_substantial`` and ``copies_text`` read them)."""
    return tuple(sorted(_readings(text)))


def _is_word_char(char: str) -> bool:
    return char.isalnum()


def quote_is_substantial(text: str, quote: str) -> bool:
    """True when ``quote`` can stand for a claim: after ``squash`` it has at least ``MIN_QUOTE_CHARS`` characters and
    ``MIN_QUOTE_WORDS`` words (whitespace-separated runs holding a letter or a digit), ``MIN_CONTENT_WORDS`` of them
    of at least ``CONTENT_LETTERS`` letters, and at one of its occurrences in
    ``text`` (both texts read as ``verify_quote`` reads them, a hyphen at a line break both ways) the characters just
    before and just after it are not letters or digits: it begins and ends on whole words. False when it does not
    occur; never raises. ``verify_quote`` is unchanged: this is a second, separate check."""
    squashed = squash(quote)
    words = [word for word in squashed.split() if any(_is_word_char(c) for c in word)]
    content = [
        word for word in words if sum(c.isalpha() for c in word) >= CONTENT_LETTERS
    ]
    if (
        len(squashed) < MIN_QUOTE_CHARS
        or len(words) < MIN_QUOTE_WORDS
        or len(content) < MIN_CONTENT_WORDS
    ):
        return False
    needles = {needle for needle in _readings(quote) if needle}
    for haystack in _haystacks(text):
        for needle in needles:
            start = haystack.find(needle)
            while start != -1:
                end = start + len(needle)
                before = haystack[start - 1] if start > 0 else " "
                after = haystack[end] if end < len(haystack) else " "
                if not _is_word_char(before) and not _is_word_char(after):
                    return True
                start = haystack.find(needle, start + 1)
    return False


def copies_text(text: str, words: str, run: int = COPY_RUN) -> bool:
    """True when ``words`` holds ``run`` or more consecutive words (whitespace-separated, after ``squash``) that occur
    verbatim in ``text``, compared as ``verify_quote`` compares: after ``squash``, case kept, a hyphen at a line break
    read both ways, in ``text`` and in ``words``. Never raises."""
    haystacks = _haystacks(text)
    for reading in _readings(words):
        tokens = reading.split(" ")
        if len(tokens) < run:
            continue
        if any(
            " ".join(tokens[at : at + run]) in haystack
            for at in range(len(tokens) - run + 1)
            for haystack in haystacks
        ):
            return True
    return False


#: a run of this many consecutive words shared with a work counts towards how much of its wording a text carries
COVER_RUN = 5


@lru_cache(maxsize=8)
def _word_index(text: str, run: int) -> tuple[dict[str, int], tuple[list[str], ...]]:
    """The work's words in the two readings of a hyphen at a line break that keep words at the same positions (the
    hyphen dropped, the hyphen kept), and each ``run``-word window of them mapped to its first position. Built once per
    work, in time linear in its length."""
    s = (
        unicodedata.normalize("NFKC", text)
        .translate(_QUOTES)
        .translate(_format_characters())
    )
    readings = tuple(
        squash(_BREAK_DROP.sub(joint, s)).split(" ") for joint in ("", "-")
    )
    index: dict[str, int] = {}
    for tokens in readings:
        for at in range(len(tokens) - run + 1):
            _ = index.setdefault(" ".join(tokens[at : at + run]), at)
    return index, readings


def covered_words(text: str, strings: Iterable[str], run: int = COVER_RUN) -> int:
    """How many distinct word positions of the work ``text`` are covered by runs of ``run`` or more consecutive words
    that ``strings`` share with it, compared as ``verify_quote`` compares (after ``squash``, case kept, a hyphen at a
    line break read both ways, in the work and in the strings). A run the work holds more than once is counted once:
    at the occurrence that continues the string's previous run, else at its first. Linear in the work's length (its
    windows are indexed once) and in the strings' words. Never raises."""
    index, readings = _word_index(text, run)
    covered: set[int] = set()
    for value in strings:
        for reading in _readings(value):
            tokens = reading.split(" ")
            previous: int | None = None
            for at in range(len(tokens) - run + 1):
                key = " ".join(tokens[at : at + run])
                start = index.get(key)
                if start is None:
                    previous = None
                    continue
                if previous is not None and any(
                    " ".join(words[previous + 1 : previous + 1 + run]) == key
                    for words in readings
                ):
                    start = previous + 1
                covered.update(range(start, start + run))
                previous = start
    return len(covered)
