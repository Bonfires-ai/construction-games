"""The three pages and the shared layer they are built on, read as text: a page defines no colour and no movement of
its own, the shared style holds one dark scheme that defines each kind once and stops everything under reduced
motion, every page puts the shared bar first and holds the two libraries before its own script, and no page declares
a name the shared script declares. The shared script's pure functions are tested by node (``page_fns.test.mjs``),
run from here when node is on the path; the palette's contrast is in ``test_contrast.py``."""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

from construction_games.analysis.codes import SENTIMENTS
from construction_games.web import server

PAGES = ("interview", "me", "ask")
SHARED_ONLY = re.compile(
    r"#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(|@keyframes|\banimation\s*:|\btransition\s*:"
)
#: a name declared at the top level of a classic script (no indentation)
DECLARED = re.compile(
    r"^(?:async\s+)?(?:const|let|var|function|class)\s+([A-Za-z_$][\w$]*)", re.M
)
HERE = Path(__file__).resolve().parent


def own_styles(name: str) -> str:
    html = (server.HERE / f"{name}.html").read_text(encoding="utf-8")
    return "".join(
        b
        for b in re.findall(r"<style[^>]*>(.*?)</style>", html, re.S)
        if "/*@page.css*/" not in b
    )


def scripts(name: str) -> list[tuple[str, str]]:
    """The page's script elements as written, each as (its attributes, its text)."""
    html = (server.HERE / f"{name}.html").read_text(encoding="utf-8")
    return re.findall(r"<script([^>]*)>(.*?)</script>", html, re.S)


@pytest.mark.parametrize("name", PAGES)
def test_a_page_defines_no_colour_and_no_movement_of_its_own(name: str):
    assert not SHARED_ONLY.search(own_styles(name))


def test_the_shared_style_defines_each_kind_once_in_its_one_dark_scheme():
    css = (server.HERE / "page.css").read_text(encoding="utf-8")
    for kind in (
        "meaning",
        "position",
        "reason",
        "objection",
        "example",
        "condition",
        "link",
    ):
        assert css.count(f"--{kind}:") == 1
        assert f".kind-{kind}" in css


def root_block() -> str:
    """The shared style's first ``:root`` block: its tokens."""
    css = (server.HERE / "page.css").read_text(encoding="utf-8")
    root = re.match(r"\s*:root \{(.*?)\n\}", css, re.S)
    assert root is not None
    return root.group(1)


def test_the_shared_look_is_one_dark_scheme_set_in_monospace_with_square_corners():
    """No light variant: the style says it is dark and asks for no other scheme. Everything is set in the system's
    monospace stack (``--mono``, no font of its own to load); corners are square (``--radius: 0``, which every rounded
    part reads); the glow is a token of its own."""
    css = (server.HERE / "page.css").read_text(encoding="utf-8")
    root = root_block()
    assert "color-scheme: dark;" in root
    assert "prefers-color-scheme" not in css
    assert re.search(r"--mono: [^;]*\bmonospace;", root)
    assert "@font-face" not in css and "@import" not in css and "url(" not in css
    assert re.search(r"--radius: 0;", root)
    assert re.search(r"--glow: [^;]+;", root)
    body = re.search(r"^body \{([^}]*)\}", css, re.M)
    assert body is not None and "font-family: var(--mono);" in body.group(1)
    for style in (css, *(own_styles(name) for name in PAGES)):
        assert set(re.findall(r"border-radius: ([^;]+);", style)) <= {"var(--radius)"}
    assert set(re.findall(r"border-radius: ([^;]+);", css)) == {"var(--radius)"}


def test_the_scanlines_and_the_dot_grid_are_plain_css_faint_still_and_off_under_more_contrast():
    """The scanlines are a layer fixed over the page that takes no pointer; the dot grid is the background of
    ``.graph``. Neither moves; both go, with the glow, when the person asks for more contrast."""
    css = (server.HERE / "page.css").read_text(encoding="utf-8")
    lines = re.search(r"^body::after \{([^}]*)\}", css, re.M)
    assert lines is not None
    for held in (
        "position: fixed;",
        "pointer-events: none;",
        "repeating-linear-gradient(",
        "var(--scanline)",
    ):
        assert held in lines.group(1), held
    grid = re.search(r"^\.graph \{([^}]*)\}", css, re.M)
    assert grid is not None and "radial-gradient(" in grid.group(1)
    for rule in (lines.group(1), grid.group(1)):
        assert not re.search(r"\banimation|\btransition", rule)
    more = re.search(
        r"^@media \(prefers-contrast: more\)[^{]*\{(.*?)\n\}", css, re.M | re.S
    )
    assert more is not None
    assert re.search(r"body::after \{[^}]*display: none;", more.group(1))
    assert re.search(r"\.graph \{[^}]*background-image: none;", more.group(1))
    assert re.search(r"--glow: none;", more.group(1))


#: what each page's own script does first: it fills the bar, named for the page it is on; a person's pages remember
#: their token for the tab first, the group page gives the token the tab remembers; an interview offers the group's
#: page only once it has ended
OPENING = {
    "ask": 'header("group", remembered());',
    "me": 'const token = tokenOfPage();\nremember(token);\nheader("mine", token);',
    "interview": 'const token = tokenOfPage();\nremember(token);\nheader("interview", token, { group: false });',
}
#: how often each page's own script fills the bar: once, and the interview once more when it has ended
FILLED = {"ask": 1, "me": 1, "interview": 2}
#: the bar's element, first in every page's body from the start, so that nothing moves when the script fills it
BAR = '<nav id="pages" class="bar" aria-label="Pages"></nav>'


@pytest.mark.parametrize("name", PAGES)
def test_every_page_as_served_puts_the_shared_bar_first_in_its_body_and_holds_no_light_scheme(
    name: str,
):
    served = server._page(name)[0].decode("utf-8")  # pyright: ignore[reportPrivateUsage]
    body = re.search(r"<body>\s*(.*)", served, re.S)
    assert body is not None and body.group(1).startswith(BAR)
    assert served.count('id="pages"') == 1
    own = re.findall(r"<script[^>]*>(.*?)</script>", served, re.S)[-1]
    assert own.lstrip().startswith('"use strict";\n' + OPENING[name])
    assert own.count("header(") == FILLED[name]
    assert "document.body.prepend(" not in own
    assert "function header(here, token, options)" in served
    assert "prefers-color-scheme" not in served


def test_the_bar_holds_one_line_of_its_height_before_the_script_fills_it():
    """The bar's element is there from the start, and as tall as one line of the bar: the top padding (the safe area
    or 4 px), a link's 44 px, the bottom padding and its border."""
    css = (server.HERE / "page.css").read_text(encoding="utf-8")
    bar = re.search(r"^\.bar \{([^}]*)\}", css, re.M)
    assert bar is not None
    held = bar.group(1)
    assert "padding: max(4px, env(safe-area-inset-top)) " in held and " 4px " in held
    assert "border-bottom: 1px solid var(--line);" in held
    assert (
        "min-height: calc(max(4px, env(safe-area-inset-top)) + 44px + 4px + 1px);"
        in held
    )
    assert re.search(r"^\.bar a \{[^}]*min-height: 44px;", css, re.M)


def test_the_bars_prompt_and_brackets_are_no_words_for_a_screen_reader():
    """They are spans hidden from screen readers (``header`` builds them: ``page_fns.test.mjs``), not generated
    content, which some readers say aloud."""
    css = (server.HERE / "page.css").read_text(encoding="utf-8")
    assert not re.search(r"\.bar[^{]*::(before|after)", css)
    assert not re.search(r'content: "[^"]*" / ""', css)


def test_an_interview_offers_the_groups_page_once_it_has_ended():
    """While the interview is open its bar has no link to the group's page (what others said could shape what one
    says); the bar is filled again, with it, once the session is finished (the session's state says so, as the end
    route's reply does)."""
    script = interview_script()
    assert re.search(
        r'if \(view\.finished && !ended\) \{\s*ended = true;\s*header\("interview", token\);\s*\}',
        script,
    )
    assert "let ended = false;" in script


def test_nothing_moves_under_reduced_motion():
    css = (server.HERE / "page.css").read_text(encoding="utf-8")
    block = css.split("@media (prefers-reduced-motion: reduce)", 1)[1]
    assert (
        "animation: none !important" in block and "transition: none !important" in block
    )


@pytest.mark.parametrize("name", PAGES)
def test_a_page_holds_the_two_libraries_before_its_own_script(name: str):
    """Rough Notation in a classic script, AutoAnimate alone in a module script, both before the page's own script
    (the last one); the shared script before it too."""
    held = scripts(name)
    bodies = [body.strip() for _, body in held]
    rough = bodies.index("/*@vendor/rough-notation.js*/")
    animate = bodies.index("/*@vendor/auto-animate.js*/")
    shared = bodies.index("/*@page.js*/")
    assert 'type="module"' not in held[rough][0]
    assert held[animate][0].strip() == 'type="module"'
    assert max(rough, animate, shared) < len(held) - 1
    assert "/*@" not in bodies[-1]


@pytest.mark.parametrize("name", PAGES)
def test_a_page_declares_no_name_the_shared_script_declares(name: str):
    """Classic scripts share one global scope: a page's ``function card`` would replace the shared one, and a page's
    ``const`` of a shared name stops the page's whole script."""
    shared = set(
        DECLARED.findall((server.HERE / "page.js").read_text(encoding="utf-8"))
    )
    own = {
        found
        for attributes, body in scripts(name)
        if "/*@" not in body and "module" not in attributes
        for found in DECLARED.findall(body)
    }
    assert {"KINDS", "card", "mark", "arrive", "waiting", "reducedMotion"} <= shared
    assert not shared & own


def test_a_line_of_my_view_is_built_with_the_shared_card():
    page = (server.HERE / "me.html").read_text(encoding="utf-8")
    assert "card(row)" in page
    assert 'class="card' not in page and 'className: "card' not in page


def test_a_card_of_my_view_is_no_button_its_kind_and_words_are():
    """Nothing interactive inside anything interactive: the card is a plain container; the kind and the words are a
    real button that opens it, beside "not quite" (a button) and its box (a textarea)."""
    page = (server.HERE / "me.html").read_text(encoding="utf-8")
    assert 'role="button"' not in page and '"role", "button"' not in page
    assert '"tabindex"' not in page and "tabIndex" not in page
    assert re.search(
        r'el\("button", \{ className: "opener", attrs: \{ type: "button"', page
    )


def test_an_argued_card_of_my_view_describes_its_opener_with_its_tags_and_lines():
    """The opener's name is the kind and the words (its aria-label); the tags and relation lines the argument adds
    inside it are its description, by the ids ``partId`` gives (a screen reader announces them after the name). A card
    with no argument has neither part, so no description, as before."""
    page = (server.HERE / "me.html").read_text(encoding="utf-8")
    script = scripts("me")[-1][1]
    told = re.search(
        r'const (\w+) = \[shown\.querySelector\("\.head \.marks"\), shown\.querySelector\("\.relations"\)\]'
        + r"\.filter\(Boolean\);\s*if \(\1\.length\) opener\.setAttribute\(\"aria-describedby\", \1\.map\(partId\)"
        + r'\.join\(" "\)\);',
        script,
    )
    assert told is not None
    assert script.index("shown.append(opener);") < told.start()
    assert page.count("aria-describedby") == 1
    shared = (server.HERE / "page.js").read_text(encoding="utf-8")
    assert 'el("span", { className: "marks" }' in shared
    assert 'el("span", { className: "head" }' in shared
    assert 'el("span", { className: "relations" }' in shared


#: what the page says above the view, at 720 px and over (the graph) and under it (the list)
INTRO_GRAPH = (
    "In your own words. Each card is something you said; a line joins it to what it is about. Open a card to see "
    "the sentence it comes from, or to say it is not quite your view."
)
INTRO_LIST = (
    "In your own words. Tap a line to see what you said. If a line is not quite your view, say so, and what you "
    "would say instead."
)


def test_my_view_says_cards_above_the_graph_and_lines_above_the_list():
    page = (server.HERE / "me.html").read_text(encoding="utf-8")
    graph = re.search(r'<p class="soft intro-graph">([^<]*)</p>', page)
    listed = re.search(r'<p class="soft intro-list">([^<]*)</p>', page)
    assert graph is not None and graph.group(1) == INTRO_GRAPH
    assert listed is not None and listed.group(1) == INTRO_LIST
    assert "a line joins it" not in listed.group(1)


def test_my_view_holds_one_media_query_at_720px_and_no_other_width():
    """The graph at 720 px and over, the list under it: one query in the page's style, the same one in its script,
    which chooses the rendering by it; the shared style names no width."""
    page = (server.HERE / "me.html").read_text(encoding="utf-8")
    assert re.findall(r"@media\s*([^{]*?)\s*\{", own_styles("me")) == [
        "(min-width: 720px)"
    ]
    assert re.findall(r"matchMedia\(\"([^\"]*)\"\)", page) == ["(min-width: 720px)"]
    css = (server.HERE / "page.css").read_text(encoding="utf-8")
    assert not re.search(r"@media[^{]*width", css)


def served_without_glitched_writer(page: str) -> str:
    """The page as served, less Glitched Writer's text: the library holds an ``innerHTML`` it reaches only with its
    ``html`` or ``letterize`` option on, and the pages use it with both off (``page_fns.test.mjs``: decode)."""
    served = server._page(page)[0].decode("utf-8")  # pyright: ignore[reportPrivateUsage]
    library = (server.HERE / "vendor" / "glitched-writer.js").read_text(
        encoding="utf-8"
    )
    return served.replace(library, "")


@pytest.mark.parametrize("name", ("innerHTML", "outerHTML", "insertAdjacentHTML"))
def test_my_view_puts_no_text_in_as_markup(name: str):
    """Neither the page as written nor as it is served (the shared script, which builds the cards and their argument,
    and the vendored libraries put inline), nor the group page as served (Glitched Writer aside: it writes text with
    its two options off), puts text in as markup."""
    assert name not in (server.HERE / "me.html").read_text(encoding="utf-8")
    assert name not in (server.HERE / "ask.html").read_text(encoding="utf-8")
    for page in ("me", "ask"):
        served = served_without_glitched_writer(page)
        assert (
            "function card(row, words)" in served
            and "function relationLines(" in served
        )
        assert name not in served, page


def test_my_views_graph_and_list_are_built_from_one_reading_of_its_lines():
    """One set of cards per session, whichever way it is drawn: the page reads a session's lines in one place."""
    page = (server.HERE / "me.html").read_text(encoding="utf-8")
    assert page.count("session.lines") == 1


def test_the_graphs_sizes_are_defined_once_in_the_shared_style_and_read_by_the_page():
    css = (server.HERE / "page.css").read_text(encoding="utf-8")
    for page, names in (
        ("me", ("--card-width", "--column-gap", "--row-gap")),
        (
            "ask",
            (
                "--node-width",
                "--node-gap",
                "--node-row-gap",
                "--node-indent",
                "--topic-gap",
            ),
        ),
    ):
        script = (server.HERE / f"{page}.html").read_text(encoding="utf-8")
        for name in names:
            assert css.count(f"{name}:") == 1, name
            assert f'"{name}"' in script, (page, name)


def test_a_curve_is_dashed_only_where_motion_is_welcome():
    """A curve draws itself as a dash that runs out. Under reduced motion no animation runs, so a dash set there would
    leave the curve undrawn: the dash is set only where motion is welcome."""
    css = (server.HERE / "page.css").read_text(encoding="utf-8")
    welcome = re.search(
        r"@media \(prefers-reduced-motion: no-preference\) \{(.*?)\n\}", css, re.S
    )
    assert welcome is not None
    assert ".curve" in welcome.group(1) and "stroke-dasharray" in welcome.group(1)
    assert css.count("stroke-dasharray") == welcome.group(1).count("stroke-dasharray")


def interview_script() -> str:
    """The interview page's own script (its last one)."""
    return scripts("interview")[-1][1]


def test_the_interview_settles_its_thread_once_and_adds_to_it_rather_than_rebuilding_it():
    """``arrive`` once, on the thread, from the page's first run; a reply adds its turns after those shown (a rebuilt
    thread would fade every turn out and in again, and be read out again from the start)."""
    script = interview_script()
    assert re.findall(r"\barrive\(([^()]*)\)", script) == ["thread"]
    assert 'const thread = byId("thread");' in script
    assert "replaceChildren" not in script


def test_the_interview_waits_with_the_shared_indicator_in_its_thread():
    script = interview_script()
    assert script.count('waiting("The interviewer is thinking")') == 1
    assert '"…"' not in script


def test_the_words_a_question_carries_are_highlighted_with_the_shared_mark():
    script = interview_script()
    assert re.search(r'\bmark\(\w+, "highlight"\)', script)
    assert 'el("span", { className: "picked", text: quote })' in script
    assert 'el("mark"' not in script
    assert "mark.carried" not in own_styles("interview")


def test_the_picked_up_words_are_set_apart_without_the_library_and_give_way_to_its_mark():
    """The highlight says "these are your own words": with the library absent a plain style says it; the library's
    mark goes in just before the words, and the plain style gives way to it."""
    css = (server.HERE / "page.css").read_text(encoding="utf-8")
    plain = re.search(r"^\.picked \{([^}]*)\}", css, re.M)
    assert plain is not None and "background: var(--accent-soft)" in plain.group(1)
    assert re.search(
        r"^\.rough-annotation \+ \.picked \{[^}]*background: none", css, re.M
    )


def test_the_composer_leaves_an_empty_place_for_a_microphone_beside_send():
    styles = own_styles("interview")
    row = re.search(r"\.composer \.row \{([^}]*)\}", styles)
    assert row is not None and "display: grid" in row.group(1)
    assert 'grid-template-areas: "answer mic send"' in row.group(1)
    assert "grid-area: answer" in styles and "grid-area: send" in styles
    assert "grid-area: mic" not in styles  # nothing stands there yet
    html = (server.HERE / "interview.html").read_text(encoding="utf-8")
    held = re.search(r'<div class="row">(.*?)</div>', html, re.S)
    assert held is not None
    assert 'id="answer"' in held.group(1) and held.group(1).count("<button") == 1
    assert 'id="send"' in held.group(1)
    markup = re.search(r"<body>(.*?)<script", html, re.S)
    assert markup is not None
    assert not re.search(r"microphone|voice|\bmic\b", markup.group(1), re.I)


def test_what_the_interview_adds_for_the_eye_alone_is_hidden_from_screen_readers():
    """The thread is read out as it grows: the mark on the words (Rough Notation's svg, an unnamed image otherwise) is
    hidden by the shared mark, as every mark on every page is (``page_fns.test.mjs``), so the page does not hide it a
    second time; the indicator as it fades out (AutoAnimate puts it back for a moment) is hidden by the page."""
    script = interview_script()
    shared = (server.HERE / "page.js").read_text(encoding="utf-8")
    held = re.search(r"\nfunction mark\(.*?\n\}\n", shared, re.S)
    assert held is not None and 'setAttribute("aria-hidden", "true")' in held.group(0)
    assert "drawn.setAttribute" not in script
    assert re.search(
        r'thinking\.setAttribute\("aria-hidden", "true"\);\s*thinking\.remove\(\);',
        script,
    )


def test_the_interview_never_scrolls_smoothly_under_reduced_motion():
    script = interview_script()
    assert script.count('"smooth"') == 1
    assert 'reducedMotion() ? "auto" : "smooth"' in script


def ask_script() -> str:
    """The group page's own script (its last one)."""
    return scripts("ask")[-1][1]


def test_the_group_page_shows_a_reading_as_the_shared_card_with_its_sentiment_in_a_tag():
    """A person's reading under a record is the shared card (the kind of its place, the words in quotation marks, and
    the argument the analysis kept for them, which the card shows), with its sentiment written in a tag; a reading
    with no sentiment coded has no tag, as before."""
    script = ask_script()
    assert (
        "card({ state: reading.state, words: reading.words, argument: reading.argument }, GROUP_WORDS)"
        in script
    )
    assert 'className: "card' not in script
    assert 'class="card' not in (server.HERE / "ask.html").read_text(encoding="utf-8")
    tagged = (
        r'if \(reading\.sentiment\) \w+\.append\(el\("span", \{ className: "tag sentiment-" \+ [^,]+, '
        + r"text: reading\.sentiment \}\)\);"
    )
    assert re.search(tagged, script)


def test_a_statements_argument_on_its_card_adds_no_colour_and_no_width():
    """The argument's styles (spec 2f) name no colour of their own: the tags are the shared ``.tag`` in the soft tone
    (a mark is no kind of statement), a relation's lead words are in its kind's tone (``.kind-<kind>`` on its line,
    from the seven kinds), and nothing sets a width; a line's clause wraps (``overflow-wrap``)."""
    css = (server.HERE / "page.css").read_text(encoding="utf-8")
    block = css[
        css.index("/* a statement's argument on its card") : css.index(
            ".card .relation .lead"
        )
    ]
    block += re.search(r"\.card \.relation \.lead \{[^}]*\}", css).group(0)  # pyright: ignore[reportOptionalMemberAccess]
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(", block)
    assert set(re.findall(r"var\((--[\w-]+)\)", block)) == {"--soft", "--tone"}
    assert not re.search(
        r"(?<![-\w])(?:min-)?width\s*:\s*[1-9]", block
    )  # min-width: 0 lets a part shrink
    assert re.search(r"\.card \.marks \{ --tone: var\(--soft\);", block)
    assert re.search(r"\.card \.relation \{[^}]*overflow-wrap: anywhere;", block)
    assert re.search(r"\.card \.head \{[^}]*flex-wrap: wrap;", block)
    shared = (server.HERE / "page.js").read_text(encoding="utf-8")
    assert 'className: "tag"' in shared


def test_the_interview_page_shows_no_card_and_so_no_argument():
    """The interview page is the conversation, not the analysis: it builds no card and reads no argument."""
    script = interview_script()
    assert "card(" not in script and "argument" not in script


def test_each_sentiment_has_a_tone_of_its_own():
    """The four sentiments the analysis codes, each a tone defined once in the shared style (its contrast:
    ``test_contrast.py``), which its tag is drawn in (``.tag`` reads ``--tone``); the page names each sentiment's tone
    and defines no colour."""
    css = (server.HERE / "page.css").read_text(encoding="utf-8")
    script = ask_script()
    for sentiment in SENTIMENTS:
        tone = sentiment.replace(" ", "-")
        assert css.count(f"--{tone}:") == 1
        assert f".sentiment-{tone} {{ --tone: var(--{tone}); }}" in css
        assert f'"{sentiment}": "{tone}"' in script


def test_the_group_page_holds_one_width_query_at_1000px_its_two_panes():
    """At 1000 px and over the graph and the panel are two panes side by side; the page's style and its script hold
    the same one query, and no other width."""
    page = (server.HERE / "ask.html").read_text(encoding="utf-8")
    assert re.findall(r"@media\s*([^{]*?)\s*\{", own_styles("ask")) == [
        "(min-width: 1000px)"
    ]
    assert re.findall(r"matchMedia\(\"([^\"]*)\"\)", page) == ["(min-width: 1000px)"]


def wide_style() -> str:
    """What the group page's own style sets at 1000 px and over."""
    wide = re.search(
        r"@media \(min-width: 1000px\) \{(.*)\}\s*$", own_styles("ask"), re.S
    )
    assert wide is not None
    return wide.group(1)


def test_a_paragraphs_records_stand_under_it_closed_until_asked_for_at_every_width():
    """The panel is one column: a paragraph's records stand under it, closed until asked for, their control ("The N
    records it rests on") shown at every width: open, an answer of a few paragraphs would be thousands of pixels of
    records in a narrow panel. Nothing about them follows the width; a pressed lit node opens the set that holds its
    record (``bringRecord``)."""
    styles = own_styles("ask")
    script = ask_script()
    assert not re.search(r"\.para \{[^}]*grid-template-columns:", styles)
    assert not re.search(r"\.records > summary \{[^}]*display: none", styles)
    assert "WIDE.matches || " not in script and "function placed(" not in script
    assert ".chosen" not in script and "shelves" not in script
    assert re.search(r'el\("details", \{ className: "records" \}', script)
    assert re.search(r"\bfound\.shelf\.open = true;", script)


def test_at_1000px_the_graph_and_the_panel_are_two_panes_each_scrolling_in_itself():
    """Under the bar the page is as tall as the screen: the graph's pane at the left, its frame scrolling both ways;
    at the right the question box, then the panel, which scrolls under it and so stays in view. Under 1000 px they
    are, in the order of the page, the question box, the graph as a list, the panel."""
    wide = wide_style()
    assert re.search(r"body \{[^}]*height: 100dvh;", wide)
    assert re.search(
        r"\.graph-pane \{[^}]*grid-column: 1; grid-row: 1 / 3;[^}]*overflow: auto;",
        wide,
    )
    assert re.search(r"\.asking \{[^}]*grid-column: 2; grid-row: 1;", wide)
    assert re.search(
        r"\.panel \{[^}]*grid-column: 2; grid-row: 2;[^}]*overflow-y: auto;", wide
    )
    html = (server.HERE / "ask.html").read_text(encoding="utf-8")
    main = re.search(r"<main[^>]*>(.*?)</main>", html, re.S)
    assert main is not None
    order = [
        main.group(1).index(f'id="{part}"') for part in ("asking", "graph", "panel")
    ]
    assert order == sorted(order)


def test_the_group_page_waits_with_the_spinner_where_the_answer_will_appear():
    """While a question is out the spinner turns beside its words where the answer will appear (a live region: the
    words are said once, the frames are hidden from screen readers); it stops, still, under reduced motion. It is taken
    out whatever the reply, even when showing it fails (``finally``)."""
    script = ask_script()
    assert script.count("The group's agent is writing") == 1
    assert "SPINNER.frames" in script and "SPINNER.interval" in script
    assert re.search(
        r'el\("span", \{ className: "spin", text: SPINNER\.frames\[0\], attrs: \{ "aria-hidden": "true" \} \}\)',
        script,
    )
    assert re.search(r"if \(!reducedMotion\(\)\) turning = setInterval\(", script)
    assert re.search(
        r"finally \{[^}]*\bclearInterval\(turning\);[^}]*\bwait\.remove\(\);", script
    )
    assert 'id="answer" class="answer" aria-live="polite"' in (
        server.HERE / "ask.html"
    ).read_text(encoding="utf-8")


def test_the_group_pages_answer_settles_as_it_arrives():
    """The answer settles as it arrives, with the shared ``arrive``; nothing else on the page does."""
    assert re.findall(r"\barrive\((.*?)\);", ask_script()) == ['byId("answer")']


def test_a_paragraph_and_its_records_are_linked_with_the_shared_marks():
    """A record pointed at or focused from the keyboard brackets its paragraph; a paragraph pointed at or focused from
    the keyboard underlines its records' headings; a quotation of a work is highlighted. Only a mouse links (touch has
    no hover), and only a focus the keyboard gave. A paragraph holds no control of its own, so it is a tab stop for
    this; a record holds its own controls and gets none: the paragraph is the one tab stop the answer adds ("-1" is
    the first reading a "Show the other" button reveals, which takes the focus and is no tab stop). Each also marks
    the graph's nodes it rests on while it is held."""
    script = ask_script()
    assert re.search(r'held\(\w+, "bracket"\)', script)
    assert re.search(r'held\(\w+, "underline"\)', script)
    assert re.search(r'\bmark\(\w+, "highlight"\)', script)
    assert 'event.pointerType === "mouse"' in script
    assert 'matches(":focus-visible")' in script
    assert 'el("p", { text: given.text, attrs: { tabindex: "0" } })' in script
    assert (
        sorted(re.findall(r'tabindex"?\s*[:,]\s*"(-?\d+)"', script))
        == [
            "-1",
            "0",
            "0",
        ]
    )  # the other "0": the panel, at 1000 px and over (test_the_panel_is_a_tab_stop_only_where_it_scrolls_in_itself)
    assert "tabIndex" not in script
    assert re.search(
        r"linking\(one\.item, \[bracket, nodesHeld\(one\.nodes\)\]\);", script
    )
    assert re.search(r"linking\(account, \[[^\]]*nodesHeld\(", script)
    assert 'classList.toggle("linked", ' in script


def test_a_quotations_highlight_is_drawn_on_its_words_not_on_its_block():
    """Rough Notation draws a highlight over each of its node's boxes: a blockquote has one, to the column's edge, past
    the end of the words; the span that holds the words (``quotation`` in page.js: ``.quoted``) has one per line."""
    script = ask_script()
    assert re.search(
        r'querySelectorAll\("\.quotation blockquote > \.quoted"\)\) highlight\(\w+\);',
        script,
    )
    assert '.quotation blockquote")' not in script


def test_the_records_list_is_named_as_its_summary_reads_at_every_width():
    """The list carries the same words as its name that the records' summary shows: one sentence, written once, for
    both."""
    script = ask_script()
    named = re.search(
        r'const (\w+) = references\.length === 1 \? "The record it rests on" : "The " \+ references\.length \+ '
        + r'" records it rests on";',
        script,
    )
    assert named is not None
    name = named.group(1)
    assert f'el("summary", {{ className: "small", text: {name} }})' in script
    assert f'el("ol", {{ attrs: {{ "aria-label": {name} }} }}, ...items)' in script
    assert script.count("records it rests on") == 1


def test_a_record_shows_at_most_eight_readings_then_a_button_for_the_others():
    script = ask_script()
    assert "const FIRST_READINGS = 8;" in script
    assert re.search(
        r'el\("button", \{ className: "[^"]*", text: "Show the other " \+ \w+\.length, attrs: \{ type: "button" \} \}\)',
        script,
    )


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not on the path")
def test_the_shared_scripts_functions_pass_their_node_tests():
    node = shutil.which("node")
    assert node is not None
    ran = subprocess.run(
        [node, "--test", str(HERE / "page_fns.test.mjs")],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert ran.returncode == 0, ran.stdout + ran.stderr


def test_the_group_page_speaks_of_people_and_never_to_the_person_asking():
    """On the group page a kind is named for a group ("Where people stand"): on the cards, and on the graph's nodes
    and the panel's title line (one helper, ``kindOf``): the words of my view ("Where you stand") speak to one person
    about their own view."""
    script = ask_script()
    assert "STATE_WORDS" not in script
    assert script.count("GROUP_WORDS") == 2


def ask_served() -> str:
    return server._page("ask")[0].decode("utf-8")  # pyright: ignore[reportPrivateUsage]


def test_the_group_page_as_served_is_the_graph_beside_its_panel_under_the_bar_with_no_map():
    """The bar, then the question box, the graph's pane (its frame, the dot grid behind it) and the panel; the grid of
    counts is gone, with its route, its styles and its shades."""
    served = ask_served()
    body = re.search(r"<body>\s*(.*)", served, re.S)
    assert body is not None and body.group(1).startswith(BAR)
    for part in (
        '<form id="asking" class="asking">',
        '<section id="graph" class="graph graph-pane" aria-labelledby="graph-title">',
        '<div id="stage" class="stage"></div>',
        '<section id="panel" class="panel" aria-labelledby="panel-title">',
    ):
        assert part in served, part
    css = (server.HERE / "page.css").read_text(encoding="utf-8")
    assert not re.search(r"\.map\b", css + own_styles("ask"))
    assert not re.search(r'class="[^"]*\bmap\b', served)
    assert "/api/map" not in served and "--shade-" not in css
    assert "function covered(" not in served and "function place(" not in served


def test_the_group_page_holds_glitched_writer_in_a_classic_script_before_the_shared_one():
    """A plain script defining the global ``GlitchedWriter``: in a classic script element, before ``page.js`` (whose
    ``decode`` uses it), put inline as its package ships it."""
    held = scripts("ask")
    bodies = [body.strip() for _, body in held]
    glitch = bodies.index("/*@vendor/glitched-writer.js*/")
    assert 'type="module"' not in held[glitch][0]
    assert glitch < bodies.index("/*@page.js*/")
    library = (server.HERE / "vendor" / "glitched-writer.js").read_text(
        encoding="utf-8"
    )
    assert library in ask_served()


def test_the_group_pages_policy_allows_nothing_but_hashes_of_its_own_scripts_and_styles():
    """Its scripts and styles each by the hash of its text and nothing else; a style is one of the page's own style
    elements (or the one Rough Notation inserts), never a pattern a script holds that looks like one."""
    html, csp = server._page("ask")  # pyright: ignore[reportPrivateUsage]
    served = html.decode("utf-8")
    hashes = r"'sha256-[A-Za-z0-9+/]+={0,2}'(?: 'sha256-[A-Za-z0-9+/]+={0,2}')*"
    for directive in ("script-src", "style-src"):
        found = re.search(rf"{directive} ([^;]*);", csp)
        assert found is not None and re.fullmatch(hashes, found.group(1)), directive
    assert "unsafe" not in csp and "http" not in csp
    outside = re.sub(r"<script[^>]*>.*?</script>", "", served, flags=re.S)
    styles = re.findall(r"<style[^>]*>(.*?)</style>", outside, re.S)
    style_src = re.search(r"style-src ([^;]*);", csp)
    assert style_src is not None
    assert len(style_src.group(1).split()) == len(styles) + len(
        server.VENDOR_STYLE_HASHES
    )


def test_the_decode_effect_is_used_on_short_plain_text_alone():
    """On a node's label as the graph first draws, on the panel's title line and on a notice (a span hidden from screen
    readers, its words beside it for them, so that no live region reads the glyphs): never on the account's
    paragraphs, a quotation or a reading's words."""
    script = ask_script()
    assert (
        sorted(set(re.findall(r"\bdecode\(([^,()]+(?:\([^()]*\))?),", script)))
        == [
            "node.label",
            "seen",
            "words",  # the title line's words: byId("panel-words"), test_the_title_line_is_not_decoded_again_…
        ]
    )
    assert re.search(
        r'const seen = el\("span", \{ attrs: \{ "aria-hidden": "true" \} \}\);', script
    )
    assert re.search(r'el\("span", \{ className: "sr", text \}\), seen', script)
    html = (server.HERE / "ask.html").read_text(encoding="utf-8")
    assert re.search(
        r'<span id="panel-words">[^<]*</span>', html
    )  # the title line's words: plain text, no element inside


def test_a_node_is_a_button_pressed_when_selected_its_marks_for_the_eye_its_count_in_words():
    """A button, ``aria-pressed`` true for the selected one alone; its name is its kind, its label and "n of m people"
    (the marks and the short count are hidden from screen readers); a lit node carries a word for them as well as its
    class, so it is not told by colour alone."""
    script = ask_script()
    assert re.search(
        r'el\("button", \{ className: [^{}]+, attrs: \{ type: "button", "aria-pressed": "false" \} \}',
        script,
    )
    assert re.search(r'\.setAttribute\("aria-pressed", String\(', script)
    assert "marks(entry.holders, entry.of)" in script
    assert re.search(
        r'el\("span", \{ className: "sr", text: people\(entry\.holders, entry\.of\) \}\)',
        script,
    )
    assert re.search(r'el\("span", \{ className: "sr", text: LIT_WORD \}\)', script)
    assert "lit(data.nodes)" in script
    assert 'classList.toggle("lit", ' in script
    css = (server.HERE / "page.css").read_text(encoding="utf-8")
    lit = re.search(r"^\.node\.lit \{([^}]*)\}", css, re.M)
    assert lit is not None
    assert "inset 0 0 0 1px var(--accent)" in lit.group(
        1
    ) and "var(--glow)" in lit.group(1)
    assert re.search(
        r'^\.node\[aria-pressed="true"\] \{[^}]*background: var\(--accent-soft\);',
        css,
        re.M,
    )


def test_the_analysis_line_goes_in_the_bar_when_the_graph_loads_and_when_an_answer_comes():
    script = ask_script()
    assert script.count('byId("analysed-line").textContent = ') == 1
    assert script.count("analysedLine(data.analysed)") == 2


def test_the_group_page_asks_for_the_graph_once():
    script = ask_script()
    assert script.count('call("GET", "/api/graph")') == 1


#: what the panel says before anything is pressed or asked: what the page is, and how to use it
INTRO = (
    "Each box is an idea the people interviewed hold, under the topic it is about, with how many of them hold it. "
    "Press one to read what they said, or ask the group a question: the ideas its answer rests on light up."
)


def test_before_anything_the_panel_says_what_the_page_is_and_how_to_use_it():
    html = (server.HERE / "ask.html").read_text(encoding="utf-8")
    intro = re.search(r'<div id="intro" class="intro">\s*<p>([^<]*)</p>\s*</div>', html)
    assert intro is not None and intro.group(1) == INTRO


def test_in_the_list_a_second_parent_is_a_line_that_selects_it():
    """Under 1000 px the graph is a list, each node drawn once: each other parent it is held under is a line under it,
    "also under" and that parent's label, which selects that parent; at 1000 px and over a dashed curve says it."""
    script = ask_script()
    assert re.search(r'text: "also under " \+ parent\.entry\.label', script)
    assert re.search(r'setAttribute\("stroke-dasharray", ', script)
    assert re.search(r"\.stage \.also-under \{ display: none; \}", wide_style())


def test_a_graph_with_no_idea_sorted_says_so_and_still_draws_what_was_said():
    """An analysis with no category at all gives only the other things said of each place: they are drawn (muted), and
    the graph's pane says in words that nothing was sorted into ideas; with nothing at all, the words alone."""
    script = ask_script()
    assert re.search(
        r"if \(!entries\.some\(\(entry\) => entry\.depth > 0 && !entry\.other\)\) "
        + r'notify\(byId\("graph-notice"\), NOTHING_YET\);\s*if \(!entries\.length\) return;',
        script,
    )
    assert 'const NOTHING_YET = "Nothing has been sorted into ideas yet.";' in script


def specificity(selector: str) -> tuple[int, int, int]:
    """A CSS selector's specificity (ids, classes, attributes and pseudo-classes, elements and pseudo-elements);
    ``:where()`` counts nothing."""
    plain = re.sub(r":where\([^)]*\)", "", selector.strip())
    ids = len(re.findall(r"#[\w-]+", plain))
    classes = len(re.findall(r"\.[\w-]+|\[[^\]]*\]|(?<!:):(?!:)[\w-]+", plain))
    elements = len(re.findall(r"(?:^|[\s>+~])[a-zA-Z][\w-]*", plain)) + len(
        re.findall(r"::[\w-]+", plain)
    )
    return ids, classes, elements


def test_an_also_under_line_wraps_and_the_list_is_never_wider_than_its_pane():
    """An "also under" line is a quiet button: page.css's ``button.quiet`` keeps a quiet button on one line
    (``white-space: nowrap``), so the line's own rule must outrank it (the page's own style comes after the shared one:
    as high is enough), or a long parent's label sets the list's width and the page scrolls sideways at 400 px. And
    whatever a line holds, the list, its pane, the panel and the page are each one column no wider than they are."""
    assert specificity("button.quiet") == (0, 1, 1)
    css = (server.HERE / "page.css").read_text(encoding="utf-8")
    quiet = re.search(r"^button\.quiet \{([^}]*)\}", css, re.M)
    assert quiet is not None and "white-space: nowrap;" in quiet.group(1)
    styles = re.sub(r"/\*.*?\*/", "", own_styles("ask"), flags=re.S)
    rules = re.findall(r"([^{}]+)\{([^{}]*)\}", styles)
    wrapping = [
        one.strip()
        for selectors, body in rules
        if "white-space: normal;" in body
        for one in selectors.split(",")
        if "also-under" in one
    ]
    assert wrapping
    assert all(specificity(one) >= specificity("button.quiet") for one in wrapping)
    narrow = styles.split("@media (min-width: 1000px)", 1)[0]
    for part in (r"\.page\.group", r"\.graph-pane", r"\.stage \.tree", r"\.panel"):
        assert re.search(
            part + r" \{[^}]*grid-template-columns: minmax\(0, 1fr\);", narrow
        ), part


def layout_script() -> str:
    """The group page's ``layout`` function."""
    found = re.search(r"\nfunction layout\(\) \{.*?\n\}\n", ask_script(), re.S)
    assert found is not None
    return found.group(0)


def test_the_graph_is_laid_out_only_once_it_is_drawn():
    """A font arriving, a resize or the width crossing 1000 px can ask for a layout before the graph has come (the
    stage then holds no curves): nothing is laid out until it is drawn."""
    assert re.match(
        r"\nfunction layout\(\) \{\n  if \(!sections\.length\) return;\n",
        layout_script(),
    )
    assert re.search(r"document\.fonts\.ready\.then\(relayout\)", ask_script())


def test_an_answer_comes_under_the_question_it_answers():
    """A node pressed while the agent writes puts its own words in the title line; the answer, when it comes, puts
    the question back."""
    answered = re.search(
        r"\nfunction answered\(data, asked\) \{(.*?)\n\}\n", ask_script(), re.S
    )
    assert answered is not None
    assert "  title(asked);" in answered.group(1)
    assert answered.group(1).index('view("answer");') < answered.group(1).index(
        "title(asked);"
    )


def test_the_panel_is_a_tab_stop_only_where_it_scrolls_in_itself():
    """At 1000 px and over the panel scrolls in itself: a tab stop, so that a keyboard can scroll it whatever it holds
    (readings alone hold nothing that takes the focus); under it, it is in the page's flow, and no tab stop. Set as
    the page loads and again when the width crosses 1000 px. Its name is its title line."""
    script = ask_script()
    assert re.search(
        r'if \(WIDE\.matches\) byId\("panel"\)\.setAttribute\("tabindex", "0"\);\s*'
        + r'else byId\("panel"\)\.removeAttribute\("tabindex"\);',
        script,
    )
    assert re.search(r"\npaneled\(\);\n", script)
    changed = re.search(
        r'WIDE\.addEventListener\("change", \(\) => \{(.*?)\n\}\);', script, re.S
    )
    assert changed is not None and "paneled();" in changed.group(1)
    html = (server.HERE / "ask.html").read_text(encoding="utf-8")
    assert '<section id="panel" class="panel" aria-labelledby="panel-title">' in html


def test_the_title_line_is_not_decoded_again_when_its_words_are_unchanged():
    """Pressing a lit node shows the answer under the same question: the title line is left as it is (page.js:
    shows), not turned to glyphs and back."""
    title = re.search(r"\nfunction title\(text\) \{(.*?)\n\}\n", ask_script(), re.S)
    assert title is not None
    assert re.search(
        r'const words = byId\("panel-words"\);\s*if \(!shows\(words, text\)\) decode\(words, text\);',
        title.group(1),
    )
