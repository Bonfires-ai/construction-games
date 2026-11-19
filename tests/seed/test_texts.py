"""Quotation check and works loader. Fixtures are invented; the works are never copied here."""

import hashlib
import zipfile
from pathlib import Path

import pytest

from construction_games.seed.texts import (
    SeedError,
    Work,
    load_bibliography,
    load_text,
    squash,
    verify_quote,
)

WORKS_DIR = Path("/mnt/ssd/at0x_relocated/Downloads")
needs_works = pytest.mark.needs_works
skip_without_works = pytest.mark.skipif(
    not WORKS_DIR.is_dir(), reason="works directory absent"
)


def _txt_work(tmp_path: Path, body: str, sha: str | None = None) -> Work:
    path = tmp_path / "w.txt"
    path.write_text(body, encoding="utf-8")
    real = hashlib.sha256(path.read_bytes()).hexdigest()
    return Work("w", "W", path, sha or real, "none")


def test_quote_across_a_line_break_matches() -> None:
    text = "The lamp stood on the\n   table by the window."
    assert verify_quote(text, "lamp stood on the table")


def test_curly_and_straight_quotes_match() -> None:
    text = "She said “the harbour’s quiet” and left."
    assert verify_quote(text, 'said "the harbour\'s quiet"')
    assert verify_quote('said "the harbour\'s quiet"', "“the harbour’s quiet”")


def test_altered_quote_fails() -> None:
    assert not verify_quote(
        "The lamp stood on the table.", "The lamp stood on the chair"
    )


def test_case_must_match() -> None:
    assert not verify_quote("The lamp stood.", "the lamp stood")


def test_quote_over_300_chars_is_refused() -> None:
    text = "word " * 200
    assert verify_quote(text, "word " * 40)
    assert not verify_quote(text, "word " * 61)  # 305 characters


def test_empty_quote_is_refused() -> None:
    assert not verify_quote("anything", "")
    assert not verify_quote("anything", " ­​ \n")


def test_soft_hyphen_and_hyphenated_line_break() -> None:
    assert squash("exam­ple") == "example"
    assert squash("exam-\nple here") == "example here"
    assert verify_quote("an exam-\nple of it", "an example of it")
    assert squash("well-known") == "well-known"


def test_changed_file_is_refused(tmp_path: Path) -> None:
    work = _txt_work(tmp_path, "invented sentence one.")
    assert load_text(work) == "invented sentence one."
    work.path.write_text("invented sentence two.", encoding="utf-8")
    with pytest.raises(SeedError):
        load_text(work)


def test_missing_file_is_refused(tmp_path: Path) -> None:
    work = Work("w", "W", tmp_path / "absent.txt", "0" * 64, "none")
    with pytest.raises(SeedError):
        load_text(work)


def test_epub_chapters_in_order_with_tags_stripped(tmp_path: Path) -> None:
    path = tmp_path / "book.epub"
    opf = (
        '<package><manifest><item id="b" href="text/b.xhtml"/><item id="a" href="text/a.xhtml"/>'
        '</manifest><spine><itemref idref="a"/><itemref idref="b"/></spine></package>'
    )
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("content.opf", opf)
        z.writestr(
            "text/a.xhtml",
            "<html><body><h1>One</h1><p>first <b>chapter</b> text</p></body></html>",
        )
        z.writestr(
            "text/b.xhtml",
            "<html><body><p>second chapter</p><script>bad()</script></body></html>",
        )
    work = Work("e", "E", path, hashlib.sha256(path.read_bytes()).hexdigest(), "none")
    text = load_text(work)
    assert "<" not in text and "bad()" not in text
    assert text.index("first chapter text") < text.index("second chapter")


def test_load_bibliography_rejects_duplicate_id_and_missing_field(
    tmp_path: Path,
) -> None:
    row = 'id = "a"\ntitle = "T"\npath = "/x"\nsha256 = "00"\nlicence = "L"\n'
    dup = tmp_path / "dup.toml"
    dup.write_text(f"[[work]]\n{row}\n[[work]]\n{row}")
    with pytest.raises(SeedError):
        load_bibliography(dup)
    short = tmp_path / "short.toml"
    short.write_text('[[work]]\nid = "a"\ntitle = "T"\n')
    with pytest.raises(SeedError):
        load_bibliography(short)
    ok = tmp_path / "ok.toml"
    ok.write_text(f"[[work]]\n{row}")
    assert [w.id for w in load_bibliography(ok)] == ["a"]


def test_shipped_manifest_lists_six_works_in_order() -> None:
    assert [w.id for w in load_bibliography()] == [
        "ethereum-localism",
        "binding-chaos-2013",
        "creation-of-me-them-us",
        "buterin-blog-blockchain",
        "buterin-blog-general",
        "proof-of-stake",
    ]


@needs_works
@skip_without_works
def test_binding_chaos_quote_is_in_the_work() -> None:
    work = next(w for w in load_bibliography() if w.id == "binding-chaos-2013")
    quote = "Peer to peer trade relationships are simply decentralized capitalism"
    assert verify_quote(load_text(work), quote)


@needs_works
@skip_without_works
@pytest.mark.parametrize("work", load_bibliography(), ids=lambda w: w.id)
def test_every_work_loads(work: Work) -> None:
    assert len(load_text(work)) > 1000
