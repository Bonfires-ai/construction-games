"""The works a seed grammar is cited from, and the exact-match quotation check.

The works are untrusted input: they are read only as data (``pdftotext``, ``zipfile`` plus
``html.parser``, plain UTF-8) and are never copied into the repo.
"""

from __future__ import annotations

import hashlib
import re
import subprocess
import tomllib
import unicodedata
import zipfile
from dataclasses import dataclass
from functools import lru_cache
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath

MANIFEST = Path(__file__).with_name("bibliography.toml")
MAX_QUOTE = 300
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
    try:
        done = subprocess.run(
            ["pdftotext", "-enc", "UTF-8", path, "-"],
            check=True,
            capture_output=True,
        )
    except FileNotFoundError as err:
        raise SeedError("pdftotext is not installed") from err
    except subprocess.CalledProcessError as err:
        raise SeedError(f"pdftotext failed on {path}") from err
    return done.stdout.decode("utf-8", errors="strict")


class _Strip(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("script", "style"):
            self._skip += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style") and self._skip:
            self._skip -= 1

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


def _spine_members(archive: zipfile.ZipFile) -> list[str]:
    """Members in spine order; an empty list if the package file cannot be used."""
    names = archive.namelist()
    opfs = [n for n in names if n.lower().endswith(".opf")]
    if not opfs:
        return []
    opf = opfs[0]
    parser = _Opf()
    parser.feed(archive.read(opf).decode("utf-8", errors="strict"))
    parser.close()
    base = PurePosixPath(opf).parent
    members = []
    for idref in parser.spine:
        href = parser.manifest.get(idref)
        if not href:
            continue
        member = (base / href.split("#")[0]).as_posix()
        member = str(
            PurePosixPath(*[p for p in PurePosixPath(member).parts if p != "."])
        )
        if member in names:
            members.append(member)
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
# soft hyphen, zero-width space/non-joiner/joiner, word joiner, byte-order mark
_INVISIBLE = dict.fromkeys([0x00AD, 0x200B, 0x200C, 0x200D, 0x2060, 0xFEFF])
_HYPHEN_BREAK = re.compile(r"(?<=\w)-\s*\n\s*(?=\w)")


def squash(s: str) -> str:
    """Normalise for matching: NFKC, straight quotes, no soft hyphens or zero-width marks,
    hyphenated line breaks joined, whitespace collapsed. Case is kept."""
    s = unicodedata.normalize("NFKC", s).translate(_QUOTES).translate(_INVISIBLE)
    s = _HYPHEN_BREAK.sub("", s)
    return re.sub(r"\s+", " ", s).strip()


def verify_quote(text: str, quote: str) -> bool:
    """True when the quotation appears in the text, exactly up to squash; never raises."""
    if len(quote) > MAX_QUOTE:
        return False
    needle = squash(quote)
    return bool(needle) and needle in squash(text)
