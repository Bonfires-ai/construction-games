"""The shared style's one dark palette, read from ``page.css``'s ``:root``, against the contrast ratio of WCAG 2: every
text colour reaches 4.5:1 on the page (``--bg``) and on a panel (``--panel``), the accent's ink on the accent, each
shade of the group's map on the count written on it, the person's ink on the accent's soft step and under the
hand-drawn highlight, and a control's edge 3:1; all text keeps 4.5:1 under the scanlines laid over the page."""

from __future__ import annotations

import re

import pytest

from construction_games.analysis.codes import SENTIMENTS
from construction_games.web import server

KINDS = ("meaning", "position", "reason", "objection", "example", "condition", "link")
TONES = tuple(sentiment.replace(" ", "-") for sentiment in SENTIMENTS)
#: every colour text is written in on the page or on a panel
TEXT = ("ink", "soft", "accent", *KINDS, *TONES)
GROUNDS = ("bg", "panel")
#: each shade of the map, with the colour its count is written in
SHADES = (("thick", "accent-ink"), ("thin", "ink"), ("empty", "soft"))

Colour = tuple[float, float, float]


def tokens() -> dict[str, str]:
    """The custom properties of the style's first ``:root`` block (its palette), comments left out."""
    css = (server.HERE / "page.css").read_text(encoding="utf-8")
    root = re.match(r"\s*:root \{(.*?)\n\}", css, re.S)
    assert root is not None, "page.css begins with its :root block"
    block = re.sub(r"/\*.*?\*/", "", root.group(1), flags=re.S)
    return {
        name: value.strip()
        for name, value in re.findall(r"(--[\w-]+):\s*([^;]+);", block)
    }


def colour(name: str) -> Colour:
    """A token's colour, which the palette writes as ``#rrggbb``."""
    value = tokens()[f"--{name}"]
    assert re.fullmatch(r"#[0-9a-f]{6}", value), (name, value)
    return (int(value[1:3], 16), int(value[3:5], 16), int(value[5:7], 16))


def luminance(given: Colour) -> float:
    """Relative luminance (WCAG 2): each sRGB channel made linear, then weighted."""

    def linear(channel: float) -> float:
        c = channel / 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (linear(channel) for channel in given)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(one: Colour, other: Colour) -> float:
    """The contrast ratio (WCAG 2): (the lighter's luminance + 0.05) / (the darker's + 0.05)."""
    high, low = sorted((luminance(one), luminance(other)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def over(top: Colour, alpha: float, ground: Colour) -> Colour:
    """``top`` at the opacity ``alpha`` laid over ``ground``, as a browser blends them (in sRGB)."""
    return (
        top[0] * alpha + ground[0] * (1 - alpha),
        top[1] * alpha + ground[1] * (1 - alpha),
        top[2] * alpha + ground[2] * (1 - alpha),
    )


def test_the_palette_is_a_dark_one_with_panels_a_step_lighter_than_the_page():
    assert luminance(colour("bg")) < luminance(colour("panel")) < 0.02
    assert luminance(colour("ink")) > 0.4


@pytest.mark.parametrize("ground", GROUNDS)
@pytest.mark.parametrize("text", TEXT)
def test_every_text_colour_reads_at_4_5_to_1_on_the_page_and_on_a_panel(
    text: str, ground: str
):
    assert contrast(colour(text), colour(ground)) >= 4.5


def test_the_accents_ink_reads_at_4_5_to_1_on_the_accent():
    """A primary button, the topic at the root of my view's graph and the map's thick shade are written in it."""
    assert contrast(colour("accent-ink"), colour("accent")) >= 4.5


@pytest.mark.parametrize(("shade", "ink"), SHADES)
def test_each_shade_of_the_map_reads_its_count_at_4_5_to_1(shade: str, ink: str):
    assert contrast(colour(f"shade-{shade}"), colour(ink)) >= 4.5


def test_the_persons_ink_reads_at_4_5_to_1_on_the_accents_soft_step():
    """A notice, the person's own turns and the plain mark on the words a question picks up are ink on it."""
    assert contrast(colour("ink"), colour("accent-soft")) >= 4.5


@pytest.mark.parametrize("ground", GROUNDS)
def test_a_controls_edge_reaches_3_to_1_on_the_page_and_on_a_panel(ground: str):
    assert contrast(colour("edge"), colour(ground)) >= 3


@pytest.mark.parametrize("ground", GROUNDS)
@pytest.mark.parametrize("tone", ("accent", *KINDS))
def test_the_persons_ink_reads_at_4_5_to_1_under_the_hand_drawn_highlight(
    tone: str, ground: str
):
    """The highlight is the node's tone (a kind's, or the accent) faded to ``HIGHLIGHT_ALPHA`` (page.js)."""
    script = (server.HERE / "page.js").read_text(encoding="utf-8")
    found = re.search(r"const HIGHLIGHT_ALPHA = (\d*\.?\d+);", script)
    assert found is not None
    band = over(colour(tone), float(found.group(1)), colour(ground))
    assert contrast(colour("ink"), band) >= 4.5


@pytest.mark.parametrize("ground", GROUNDS)
@pytest.mark.parametrize("text", TEXT)
def test_text_keeps_4_5_to_1_under_the_scanlines(text: str, ground: str):
    """A scanline lies over the text and what it is written on alike, at ``--scanline``'s colour and opacity."""
    found = re.fullmatch(
        r"rgba\((\d+), (\d+), (\d+), (\d*\.?\d+)\)", tokens()["--scanline"]
    )
    assert found is not None
    line = (float(found.group(1)), float(found.group(2)), float(found.group(3)))
    alpha = float(found.group(4))
    assert 0 < alpha <= 0.12  # faint
    written = over(line, alpha, colour(text))
    assert contrast(written, over(line, alpha, colour(ground))) >= 4.5
