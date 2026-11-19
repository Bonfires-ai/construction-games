"""Quotation check and works loader. Fixtures are invented; the works are never copied here."""

import hashlib
import zipfile
from pathlib import Path
from unittest import mock
import subprocess

import pytest

from construction_games.seed.texts import (
    SeedError,
    Work,
    load_bibliography,
    load_text,
    _Opf,
    _spine_members,
    copies_text,
    covered_words,
    quote_is_substantial,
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
    assert not verify_quote("anything", " \u00ad\u200b \n")


def test_soft_hyphen_and_hyphenated_line_break() -> None:
    assert squash("exam\u00adple") == "example"
    assert squash("well-known") == "well-known"
    assert squash("exam-\nple here") == "exam- ple here"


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
    assert verify_quote(text, "One first chapter text")
    assert not verify_quote(text, "Onefirst")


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


def test_real_hyphen_at_a_line_break_is_kept_in_one_reading() -> None:
    assert verify_quote("a well-\nknown fact", "well-known")
    assert verify_quote("a well-\nknown fact", "wellknown")
    assert verify_quote("an exam-\nple of it", "an example of it")
    assert verify_quote("an exam-\nple of it", "exam-ple")
    assert verify_quote("a well-known fact", "a well-known fact")


def test_quote_with_hyphen_break_is_tried_both_ways() -> None:
    assert verify_quote("a well-known fact", "a well-\nknown fact")
    assert verify_quote("an example here", "an exam-\nple here")


def test_word_split_across_a_page_header_is_not_joined() -> None:
    text = "an exam-\n\f12 Chapter title\nple of it"
    assert not verify_quote(text, "example")
    assert not verify_quote(text, "exam-ple")


def test_adjacent_blocks_are_not_fused(tmp_path: Path) -> None:
    path = tmp_path / "b.epub"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("a.xhtml", "<h1>One</h1><p>BBB</p>x<br/>y")
    work = Work("e", "E", path, hashlib.sha256(path.read_bytes()).hexdigest(), "n")
    text = load_text(work)
    assert verify_quote(text, "One BBB")
    assert not verify_quote(text, "OneBBB")
    assert verify_quote(text, "x y")


def _epub(tmp_path: Path, opf: str, members: dict[str, str]) -> Work:
    path = tmp_path / "e.epub"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("OEBPS/content.opf", opf)
        for name, body in members.items():
            z.writestr(name, body)
    return Work("e", "E", path, hashlib.sha256(path.read_bytes()).hexdigest(), "n")


def _opf(*hrefs: str) -> str:
    items = "".join(f'<item id="i{n}" href="{h}"/>' for n, h in enumerate(hrefs))
    refs = "".join(f'<itemref idref="i{n}"/>' for n in range(len(hrefs)))
    return f"<package><manifest>{items}</manifest><spine>{refs}</spine></package>"


def test_epub_percent_encoded_and_parent_hrefs_resolve(tmp_path: Path) -> None:
    work = _epub(
        tmp_path,
        _opf("ch%201.xhtml", "../shared/two.xhtml"),
        {
            "OEBPS/ch 1.xhtml": "<p>alpha</p>",
            "shared/two.xhtml": "<p>beta</p>",
            "OEBPS/aaa.xhtml": "<p>decoy</p>",
        },
    )
    text = load_text(work)
    assert verify_quote(text, "alpha beta")
    assert not verify_quote(text, "decoy")


def test_epub_unresolvable_or_escaping_href_raises(tmp_path: Path) -> None:
    work = _epub(tmp_path, _opf("a.xhtml", "gone.xhtml"), {"OEBPS/a.xhtml": "<p>a</p>"})
    with pytest.raises(SeedError, match="gone.xhtml"):
        load_text(work)
    esc = _epub(tmp_path, _opf("../../out.xhtml"), {"OEBPS/a.xhtml": "<p>a</p>"})
    with pytest.raises(SeedError, match="out.xhtml"):
        load_text(esc)


def test_epub_follows_spine_order_not_name_order(tmp_path: Path) -> None:
    work = _epub(
        tmp_path,
        _opf("z.xhtml", "a.xhtml"),
        {"OEBPS/a.xhtml": "<p>second</p>", "OEBPS/z.xhtml": "<p>first</p>"},
    )
    assert verify_quote(load_text(work), "first second")
    assert not verify_quote(load_text(work), "second first")


def test_epub_without_a_spine_falls_back_to_name_order(tmp_path: Path) -> None:
    work = _epub(
        tmp_path,
        "<package><manifest></manifest></package>",
        {"OEBPS/z.xhtml": "<p>last</p>", "OEBPS/a.xhtml": "<p>first</p>"},
    )
    assert verify_quote(load_text(work), "first last")


def test_pdf_timeout_raises_seed_error(tmp_path: Path) -> None:
    pdf = tmp_path / "-odd.pdf"
    pdf.write_bytes(b"%PDF-1.0")
    work = Work("p", "P", pdf, hashlib.sha256(pdf.read_bytes()).hexdigest(), "n")
    with mock.patch(
        "construction_games.seed.texts.subprocess.run",
        side_effect=subprocess.TimeoutExpired("pdftotext", 120),
    ):
        with pytest.raises(SeedError, match="timed out"):
            load_text(work)


def test_pdf_path_is_absolute_and_call_has_a_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pdf = tmp_path / "-odd.pdf"
    pdf.write_bytes(b"%PDF-1.0")
    monkeypatch.chdir(tmp_path)
    work = Work(
        "p", "P", Path("-odd.pdf"), hashlib.sha256(pdf.read_bytes()).hexdigest(), "n"
    )
    cmds: list[list[str]] = []
    kws: list[dict[str, object]] = []

    def fake(cmd: list[str], **kw: object) -> subprocess.CompletedProcess[bytes]:
        cmds.append(cmd)
        kws.append(dict(kw))
        return subprocess.CompletedProcess(cmd, 0, b"text", b"")

    with mock.patch("construction_games.seed.texts.subprocess.run", fake):
        assert load_text(work) == "text"
    assert cmds[0][-2].startswith("/")
    assert kws[0]["timeout"] == 120


@needs_works
@skip_without_works
def test_real_epub_resolves_every_spine_item() -> None:
    import zipfile as zf

    work = next(w for w in load_bibliography() if w.id == "creation-of-me-them-us")
    with zf.ZipFile(work.path) as archive:
        opf = next(n for n in archive.namelist() if n.lower().endswith(".opf"))
        parser = _Opf()
        parser.feed(archive.read(opf).decode("utf-8"))
        assert len(parser.spine) > 0
        assert len(_spine_members(archive)) == len(parser.spine)


INVENTED = (
    "The orchard cooperative keeps one ledger for every grower, and a well-\n"
    "known rule says the ledger is read aloud each spring.\n\n"
    "Nobody should own the irrigation channels, because water belongs to the valley."
)


@pytest.mark.parametrize(
    "quote",
    [
        "e",  # one letter
        "the",  # a function word
        "ledger",  # a bare term
        "rchard cooperative keeps one ledger",  # starts inside a word
        "orchard cooperative keeps one ledg",  # ends inside a word
        "keeps one ledger",  # three words
        "a b c d e",  # four words, under 20 characters
        "not in the invented text at all",  # not there
    ],
)
def test_a_trivial_or_cut_quotation_is_not_substantial(quote: str) -> None:
    assert not quote_is_substantial(INVENTED, quote)


@pytest.mark.parametrize(
    "quote",
    [
        "ledger is read aloud",  # four words, 20 characters, three of four letters or more
        "The orchard cooperative keeps one ledger",  # at the start of the text
        "because water belongs to the valley.",  # at the end, with its full stop
        "a well-known rule says",  # across a hyphenated line break, read with the hyphen kept
        "the ledger is read aloud",
    ],
)
def test_a_quotation_of_four_whole_words_is_substantial(quote: str) -> None:
    assert verify_quote(INVENTED, quote)
    assert quote_is_substantial(INVENTED, quote)


def test_one_occurrence_on_word_boundaries_is_enough() -> None:
    text = "the swarm keeps no ledgers here; the swarm keeps no ledger here"
    assert quote_is_substantial(text, "the swarm keeps no ledger")


def test_copies_text_finds_a_run_of_twelve_words() -> None:
    copied = "Nobody should own the irrigation channels, because water belongs to the valley."
    assert copies_text(INVENTED, copied)  # twelve words, all in the text
    assert copies_text(INVENTED, f"As the work puts it, {copied} So it says.")
    assert copies_text(
        INVENTED,
        "the ledger is read aloud each spring. Nobody should own the irrigation",
    )
    # eleven words in a row, or short shared phrases, are not a copy
    assert not copies_text(
        INVENTED, "should own the irrigation channels, because water belongs to the"
    )
    assert not copies_text(
        INVENTED,
        "No one owns the channels: water is the valley's, and one ledger serves every grower.",
    )
    assert not copies_text(INVENTED, copied.lower())  # case matters, as for quotations


def test_load_bibliography_refuses_a_work_id_that_is_not_a_slug(tmp_path: Path) -> None:
    for bad in ("Ethereum", "a_b", "../escape", "a/b", "a b", "", "é"):
        manifest = tmp_path / "bad.toml"
        manifest.write_text(
            f'[[work]]\nid = "{bad}"\ntitle = "T"\npath = "/x"\nsha256 = "00"\nlicence = "L"\n'
        )
        with pytest.raises(SeedError):
            load_bibliography(manifest)
    ok = tmp_path / "ok.toml"
    ok.write_text(
        '[[work]]\nid = "a-2013"\ntitle = "T"\npath = "/x"\nsha256 = "00"\nlicence = "L"\n'
    )
    assert [w.id for w in load_bibliography(ok)] == ["a-2013"]


@pytest.mark.parametrize(
    "mark",
    [
        "\u00ad",
        "\u200b",
        "\u200e",
        "\u202e",
        "\u2063",
        "\u2066",
        "\u061c",
        "\ufeff",
        "\U000e0041",
    ],
    ids=[
        "soft-hyphen",
        "zwsp",
        "lrm",
        "rlo",
        "invisible-separator",
        "lri",
        "alm",
        "bom",
        "tag",
    ],
)
def test_squash_removes_every_format_character(mark: str) -> None:
    assert squash(f"the led{mark}ger book") == "the ledger book"
    assert verify_quote(f"the led{mark}ger is read aloud", "the ledger is read aloud")


def test_a_quotation_needs_three_words_of_four_letters() -> None:
    text = "the ledger is read aloud, and the sum of the and to the in a of it keeps one ledger for all"
    assert verify_quote(text, "of the and to the in a of")
    assert not quote_is_substantial(
        text, "of the and to the in a of"
    )  # no word of four letters
    assert not quote_is_substantial(text, "keeps one ledger for")  # two: keeps, ledger
    assert quote_is_substantial(
        text, "the ledger is read aloud"
    )  # three: ledger, read, aloud


def test_copies_text_reads_the_words_both_ways_at_a_hyphenated_line_break() -> None:
    work = "Nobody should own the irrigation channels, because water belongs to the valley."
    assert copies_text(
        work,
        "Nobody should own the irri-\ngation channels, because water belongs to the valley.",
    )
    assert copies_text(
        work,
        "Nobody should own the irri\u2063gation channels, because water belongs to the valley.",
    )
    assert copies_text(
        work,
        "Nobody should own the irrigation channels, because water belongs to the",
        run=11,
    )
    assert not copies_text(
        work, "Nobody should own the irrigation channels, because water belongs to the"
    )


def test_a_works_readings_are_prepared_once() -> None:
    from construction_games.seed import texts as module

    quotes = [
        "ledger is read aloud",
        "the ledger is read",
        "not in the text at all",
        "e",
    ]
    module._haystacks.cache_clear()  # pyright: ignore[reportPrivateUsage]
    found = [verify_quote(INVENTED, q) for q in quotes]
    info = module._haystacks.cache_info()  # pyright: ignore[reportPrivateUsage]
    assert (info.misses, info.hits) == (
        1,
        len(quotes) - 1,
    )  # the work's readings, prepared once
    assert found == [True, True, False, True]
    module._haystacks.cache_clear()  # pyright: ignore[reportPrivateUsage]
    first = [
        (
            verify_quote(INVENTED, q),
            quote_is_substantial(INVENTED, q),
            copies_text(INVENTED, q),
        )
        for q in quotes
    ]
    again = [
        (
            verify_quote(INVENTED, q),
            quote_is_substantial(INVENTED, q),
            copies_text(INVENTED, q),
        )
        for q in quotes
    ]
    assert (
        first
        == again
        == [
            (True, True, False),
            (True, False, False),
            (False, False, False),
            (True, False, False),
        ]
    )


COVER_WORK = (
    "The orchard cooperative keeps one ledger for every grower and the ledger is read aloud each spring "
    "so that nobody forgets who planted which row of the old valley."
)


@pytest.mark.parametrize(
    ("strings", "covered"),
    [
        (["a claim in other words entirely"], 0),
        (["it says one ledger for every grower here"], 5),  # one run of five words
        (
            ["one ledger for every grower", "for every grower and the"],
            7,
        ),  # overlapping runs, counted once
        (["one ledger for every grower; and"], 0),  # punctuation is part of a word
        (
            ["one led" + chr(0xAD) + "ger for every grower"],
            5,
        ),  # a soft hyphen hides nothing
        (["one ledger for every"], 0),  # four words are not a run
        (["keeps one ledger", "for every grower"], 0),  # two short runs, not one
        (["the old valley.", "nobody forgets who planted which row"], 6),
    ],
)
def test_covered_words_counts_the_work_positions_runs_of_five_share(
    strings: list[str], covered: int
) -> None:
    assert covered_words(COVER_WORK, strings) == covered


def test_covered_words_reads_a_hyphenated_line_break_both_ways() -> None:
    work = "a well-\nknown rule says the ledger is read aloud"
    assert covered_words(work, ["a well-known rule says the"]) == 5
    assert covered_words(work, ["a wellknown rule says the"]) == 5
