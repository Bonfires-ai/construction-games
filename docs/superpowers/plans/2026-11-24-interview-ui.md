# One look for the three pages: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The interview page, my view and the group page share one look built from one shared layer; my view is a
graph in which a statement appears once.

**Architecture:** Everything that makes the look (the colours of the seven kinds, the card, the hand-drawn mark, how
things arrive, how the page waits) lives once in `web/page.css` and `web/page.js`; a page adds only its own layout.
Two small libraries are copied into `web/vendor/` and put inline by the server, as the shared style and script
already are, so no page asks another site for anything. The server sends each line of a view with the line it hangs
from, and lists statements, not readings.

**Tech Stack:** Python 3.12 standard-library HTTP server; plain HTML, CSS and JavaScript (no framework, no build
step); Rough Notation 0.5.1 and AutoAnimate 0.11.0 (both MIT), vendored; pytest; node 24 for the tests of the pages'
pure functions; headless Chrome for the look.

**Spec:** `docs/superpowers/specs/2026-11-24-interview-ui-design.md` (approved 2026-11-24). Read it first; its
sections "One look" and A to E are referred to by those names below.

## Global Constraints

- No framework and no build step. No request to another site from any page: no `src=` or `href=` to another origin.
- Every page keeps a policy that allows only its own inline scripts and styles by sha256 hash (`csp_for`); never
  `unsafe-inline`, never `unsafe-eval`, no inline `style=` attribute and no inline handler in markup.
  `test_every_page_carries_a_csp_holding_a_hash_of_each_inline_script_and_style` keeps passing.
- Every piece of text reaches a page by `textContent` or as a text node. Never `innerHTML` with data.
- No person id, token, session id or row id reaches a page or a log. Logs hold counts only. New routes serve counts.
- A page's own `<style>` block holds layout only: no colour literal (`#…`, `rgb(`, `hsl(`), no `transition`,
  `animation` or `@keyframes`. Those live in `page.css`.
- The kind of a statement is always written; colour is never the only sign. Edges of controls and cards reach 3:1
  against their background, text 4.5:1, in both colour schemes.
- Under `prefers-reduced-motion: reduce` nothing moves or draws; everything is shown in its final state.
- Below 720 px of width my view is the list, not the graph.
- A library that cannot be used without a build step, or cannot run under the policy without widening it beyond one
  added style hash, is dropped and its effect done in CSS; the report says so. The pages must work in full with the
  libraries absent.
- Process: interpreter `/home/at0x/Vaults/Bonfires/construction-games/.venv/bin/python`; node at
  `/home/at0x/.nvm/versions/node/v24.22.0/bin` (put it first on `PATH` for the test runs); ruff format and check on
  touched Python files (`/home/at0x/miniconda3/bin/ruff`); one basedpyright run per task; the fast suite green at
  each commit; plain `git add <files>` and `git commit -m`. No downloads by an implementer: the controller fetches
  the two library files after the operator's yes. No model or network call, no engine except the dry run in Task 8.

## Review Focus

The inputs the spec implies and no page test would otherwise meet, most likely first. Each is pinned by a test in
the task named.

1. **A library is missing or throws** (blocked, dropped by the rule above, or a browser without the API it needs):
   every page still works in full and shows no error; marks and movement are simply absent. (Task 2)
2. **A view with no line, one line, or lines whose parent is not listed**: the graph shows what there is, each
   orphan hanging from the topic, and a topic with no line shows the present note, not an empty graph. (Tasks 3, 4)
3. **A very long statement, or one unbroken string of 200 characters**: the card wraps inside its width and no card
   overlaps another. (Task 4)
4. **The window crosses 720 px while a "not quite" box holds typed words**: the words and the open boxes survive the
   change between graph and list, and what is sent is the same. (Task 4)
5. **Two overlapping readings where the person corrected one of them in an earlier check**: the view shows the
   statement once or not at all, never the corrected words again. (Task 3)

---

### Task 1: The two libraries, copied in and proved under the pages' policy

A check with a stop rule, before anything is built on the libraries.

**Files:**
- Create: `src/construction_games/web/vendor/rough-notation.js`, `src/construction_games/web/vendor/auto-animate.js`
  (the controller places the package files, untouched), `src/construction_games/web/vendor/README.md`,
  `src/construction_games/web/vendor/LICENSE-rough-notation`, `src/construction_games/web/vendor/LICENSE-auto-animate`
- Modify: `src/construction_games/web/server.py` (`_page`, `csp_for`)
- Test: `tests/web/test_server.py`

**Interfaces:**
- Produces: a page that holds the marker `/*@vendor/rough-notation.js*/` or `/*@vendor/auto-animate.js*/` inside a
  `<script>` element gets that file's text in its place. After the scripts run, `window.RoughNotation.annotate(node,
  config)` and `window.autoAnimate(parent, config)` exist, or are `undefined` for a library that was dropped.
  `VENDOR_STYLE_HASHES: tuple[str, ...]` in `server.py`: sha256 sources (`'sha256-…'`) of style text a vendored
  library inserts at run time, added to every page's `style-src`.

- [ ] **Step 1: Find the build of each library that runs as a plain inline script.** Read the two package files the
  controller placed. Rough Notation: the build that defines a global (`RoughNotation`) with no `import`/`export`.
  AutoAnimate ships as an ES module: it goes in a `<script type="module">` whose last line, added by `_page` and
  not by editing the file, is `window.autoAnimate = autoAnimate;` (write that line as
  `vendor/auto-animate.global.js`). Record in `vendor/README.md` for each: package, version, the file inside the
  package, licence, sha256 of the file, and how it is exposed.
- [ ] **Step 2: Write the failing tests.**

```python
def test_a_vendored_library_is_put_inline_and_allowed_by_its_hash(site: Site):
    token = mint(site.data)["cosmolocalism"]
    status, headers, html = site.request("GET", f"/s/{token}")
    assert status == 200
    assert "/*@vendor/" not in html  # every marker was filled
    scripts = re.findall(r"<script[^>]*>(.*?)</script>", html, re.S)
    allowed = set(re.search(r"script-src ([^;]*)", headers["content-security-policy"]).group(1).split())
    assert {_sha256(body) for body in scripts} == allowed


def test_a_page_naming_a_library_that_is_not_vendored_fails_at_start_not_in_the_browser(tmp_path: Path):
    with pytest.raises(FileNotFoundError):
        server._filled("<script>/*@vendor/nothing-here.js*/</script>")


def test_the_vendor_readme_names_each_file_with_its_version_licence_and_hash():
    readme = (server.HERE / "vendor" / "README.md").read_text(encoding="utf-8")
    for held in sorted((server.HERE / "vendor").glob("*.js")):
        if held.name.endswith(".global.js"):
            continue
        assert held.name in readme
        assert hashlib.sha256(held.read_bytes()).hexdigest() in readme
```

- [ ] **Step 3: Run them; they fail** (`_filled` does not exist; the markers are not filled).
- [ ] **Step 4: Implement `_filled(html: str) -> str` in `server.py`** (every `/*@NAME*/` marker replaced by the
  text of `HERE / NAME`; `page.css` and `page.js` go through it too; a missing file raises `FileNotFoundError`) and
  make `_page` use it. `csp_for` appends `VENDOR_STYLE_HASHES` to `style-src`.
- [ ] **Step 5: Prove both libraries under the real policy in a real browser.** Add the two markers to
  `interview.html` in their own script elements, with a few throwaway lines that call `annotate` on the heading and
  `autoAnimate` on the thread. Start the server through the test fixture's site (no model, no engine) and load the
  page in headless Chrome with console logging (`google-chrome --headless=new --enable-logging=stderr
  --virtual-time-budget=4000 --dump-dom URL`). Passing means: the mark's SVG is in the DOM and **no line of the
  console reports a Content Security Policy violation**. Known risk: Rough Notation inserts a `<style>` element with
  its keyframes at run time, which the policy blocks; the fix is that style's exact hash in
  `VENDOR_STYLE_HASHES` (compute it from the text the library inserts; a test asserts the hash matches that text
  as found in the vendored file). Remove the throwaway lines afterwards; the markers stay out of the pages until
  Task 2.
- [ ] **Step 6: Stop rule.** If a library needs more than that (an inline `style=` attribute set through markup, a
  worker, `eval`, a build step), drop it: delete its files, note it in the README and the report, and leave its
  global undefined. Do not widen the policy further.
- [ ] **Step 7: Run the fast suite; commit** (`feat(web): the two libraries, vendored and inline under the policy`).

### Task 2: The shared layer, and the three pages moved onto it

Nothing a person can do changes in this task; what changes is where the look is defined.

**Files:**
- Modify: `src/construction_games/web/page.css`, `src/construction_games/web/page.js`,
  `src/construction_games/web/interview.html`, `src/construction_games/web/me.html`,
  `src/construction_games/web/ask.html`
- Create: `tests/web/test_pages.py`, `tests/web/page_fns.test.mjs`

**Interfaces:**
- Consumes: `window.RoughNotation`, `window.autoAnimate` (Task 1), either of which may be undefined.
- Produces, in `page.css`: custom properties `--meaning`, `--position`, `--reason`, `--objection`, `--example`,
  `--condition`, `--link` (both colour schemes), `--t-arrive: 200ms`, `--t-draw: 700ms`, `--ease: ease-out`;
  classes `.card` (with `.card .state`, `.card .words`, `.card .behind`), `.kind-<state>` (sets `--tone` to that
  kind's colour), `.wait` (the three dots), `.tag` (a small written tag in a tone).
- Produces, in `page.js`:
  - `const KINDS = ["meaning", "position", "reason", "objection", "example", "condition", "link"]`
  - `card(row) -> HTMLElement`: `row` is `{state, words, said?, sentiment?}`; a `.card.kind-<state>` holding the
    kind in words (`STATE_WORDS`) and the words in quotation marks; `said` and `sentiment` are not rendered by it.
  - `mark(node, style) -> {show(), remove()}`: `style` is one of `"highlight"`, `"underline"`, `"box"`,
    `"crossed"`, `"bracket"`; one stroke width (2), the ink is the node's `--tone` (the accent when it has none),
    drawing time `--t-draw`; already drawn under reduced motion; a no-op object when the library is absent or throws.
  - `arrive(parent)`: children added to or moved in `parent` settle over `--t-arrive`; a no-op when the library is
    absent, under reduced motion, or when it throws.
  - `waiting(text) -> HTMLElement`: the `.wait` indicator with `text` for screen readers.
  - `reducedMotion() -> boolean`.
  - Functions that touch no DOM are written so that node can load `page.js` and call them (see the test step);
    Tasks 4 and 7 add two more of that kind (`tidy`, `questionFor`).

- [ ] **Step 1: Write the failing tests.** `tests/web/test_pages.py` reads the three page files and the shared ones
  as text:

```python
PAGES = ("interview", "me", "ask")
SHARED_ONLY = re.compile(r"#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(|@keyframes|\banimation\s*:|\btransition\s*:")


def own_styles(name: str) -> str:
    html = (server.HERE / f"{name}.html").read_text(encoding="utf-8")
    return "".join(b for b in re.findall(r"<style[^>]*>(.*?)</style>", html, re.S) if "/*@page.css*/" not in b)


@pytest.mark.parametrize("name", PAGES)
def test_a_page_defines_no_colour_and_no_movement_of_its_own(name: str):
    assert not SHARED_ONLY.search(own_styles(name))


def test_the_shared_style_defines_each_kind_in_both_colour_schemes():
    css = (server.HERE / "page.css").read_text(encoding="utf-8")
    light, dark = css.split("@media (prefers-color-scheme: dark)", 1)
    for kind in ("meaning", "position", "reason", "objection", "example", "condition", "link"):
        assert f"--{kind}:" in light and f"--{kind}:" in dark
        assert f".kind-{kind}" in css


def test_nothing_moves_under_reduced_motion():
    css = (server.HERE / "page.css").read_text(encoding="utf-8")
    block = css.split("@media (prefers-reduced-motion: reduce)", 1)[1]
    assert "animation: none !important" in block and "transition: none !important" in block
```

  and `tests/web/page_fns.test.mjs` (run by a pytest test that calls `node --test` on it and is skipped when
  `shutil.which("node")` is None) loads `page.js` with a small stand-in for `document` and `window` and asserts:
  `mark(node, "highlight")` returns an object with `show` and `remove` and does not throw when
  `window.RoughNotation` is undefined, and when `annotate` throws; `arrive(parent)` does not throw when
  `window.autoAnimate` is undefined or throws; `card({state: "reason", words: "x"})` has the class `kind-reason`,
  the text `Because` and the text `“x”`.
- [ ] **Step 2: Run them; they fail.**
- [ ] **Step 3: Write the shared layer** in `page.css` and `page.js` as the Interfaces block says. The kind colours
  start from the mock-up's (`mockups/my-view-graph.template.html` in the ledger folder, its `:root` blocks) and are
  adjusted to the contrast floors in Global Constraints. Add the two vendor markers to each page, before the page's
  own script.
- [ ] **Step 4: Move the three pages onto it** with no change in what they do: each page's colours and transitions
  go to the shared layer, the line of a view and the reading under a record are built with `card`, and the present
  flat `mark.carried` stays for now (Task 5 replaces it).
- [ ] **Step 5: Run the new tests and the fast suite; all pass.** `tests/web/test_server.py` passes unchanged.
- [ ] **Step 6: Commit** (`refactor(web): one shared layer for the look of the three pages`).

### Task 3: The view lists statements, each with the line it hangs from

**Files:**
- Modify: `src/construction_games/analysis/statements.py`, `src/construction_games/interview/recap.py`,
  `src/construction_games/web/server.py`, and every other caller of `recap.lines` (find them all)
- Test: `tests/analysis/test_statements.py`, `tests/interview/test_recap.py`, `tests/web/test_server.py`

**Interfaces:**
- Produces:
  - `Statement.fills: tuple[Fill, ...]` (`analysis/statements.py`): every entry of the statement's group, in order
    of arrival; `Statement.fill` is one of them.
  - `recap.lines(state: SessionState, events: Sequence[Event]) -> tuple[Line, ...]`: as today, but an entry is
    listed only when it stands for a statement that counts; the order is unchanged for the lines that remain.
  - `recap.rivals(state: SessionState, events: Sequence[Event], line: Line) -> tuple[Line, ...]`: the lines of the
    other entries of that line's statement (empty when it has none).
  - `recap.parents(state: SessionState, listed: Sequence[Line]) -> tuple[int | None, ...]`: for each line, the
    place in `listed` of the line it hangs from in the graph, or None for the topic: a meaning and a position give
    None; a reason, objection, condition or link gives its position line; an example gives its own reason; any line
    whose parent is not listed gives None. `recap.layout` is unchanged in what it returns.
  - Each line the server sends for a view (`_tree`) gains `"parent": int | None`.
  - The member check: "not quite" on a line rejects that line and every rival of it; "that is my view" confirms the
    line that stands and leaves its rivals as they are. `shown` (the hash a check must match) is computed from the
    statements' lines.

- [ ] **Step 1: Write the failing tests** (build the states with the existing test helpers of each file):

```python
# tests/analysis/test_statements.py
def test_a_statement_holds_every_entry_of_its_group():
    # two readings of one state in one turn whose words overlap
    (only,) = [s for s in statements(graph, events) if s.counts]
    assert set(only.fills) == {whole_sentence, inner_words} and only.fill in only.fills

# tests/interview/test_recap.py
def test_overlapping_readings_of_one_state_and_turn_are_one_line():
    assert len([line for line in lines(state, events) if line[0] == "meaning"]) == 1

def test_one_sentence_read_at_two_places_stays_two_lines():
    assert {line[0] for line in lines(state, events)} >= {"meaning", "reason"}

def test_the_rivals_of_a_line_are_the_other_readings_of_its_statement():
    assert rivals(state, events, standing_line) == (other_line,)

def test_a_position_and_a_meaning_hang_from_the_topic_and_an_example_from_its_reason():
    listed = lines(state, events)
    by_state = {line[0]: at for at, line in enumerate(listed)}
    hung = parents(state, listed)
    assert hung[by_state["meaning"]] is None and hung[by_state["position"]] is None
    assert hung[by_state["reason"]] == by_state["position"]
    assert hung[by_state["example"]] == by_state["reason"]

def test_a_line_whose_parent_is_not_listed_hangs_from_the_topic():
    assert parents(state, lines(state, events)) == (None,)   # a lone reason

# tests/web/test_server.py
def test_my_view_shows_a_statement_once_and_says_what_each_line_hangs_from(site: Site): ...
    # two overlapping notes on one turn -> one line; every line has "parent"; a position's is None

def test_not_quite_on_a_statement_withdraws_every_reading_of_it(site: Site): ...
    # after the check and a replay, neither reading counts, and the view of the next analysis shows neither

def test_that_is_my_view_confirms_the_reading_that_stands(site: Site): ...

def test_a_reading_corrected_in_an_earlier_check_does_not_come_back_through_its_rival(site: Site): ...
```

- [ ] **Step 2: Run them; they fail.**
- [ ] **Step 3: Implement.** `interview/recap.py` importing `analysis/statements.py` is new: check that no import
  circle results by starting each program once in a subprocess (`python -m construction_games.web.server --help`,
  `python -m construction_games.study --help`) and add that as a test. If the member check's grading cannot reject
  a rival without changing the fold in `interview/state.py`, stop with NEEDS_CONTEXT and say where.
- [ ] **Step 4: Run the three test files and the fast suite; all pass.** Tests that pinned two lines for
  overlapping readings are changed, and the report lists each.
- [ ] **Step 5: Commit** (`feat(view): a statement appears once, with the line it hangs from`).

### Task 4: My view as a graph

**Files:**
- Modify: `src/construction_games/web/me.html`, `src/construction_games/web/page.js`,
  `src/construction_games/web/page.css` (the graph's curves and the cards' movement: colour and movement live there)
- Test: `tests/web/page_fns.test.mjs`, `tests/web/test_pages.py`

**Interfaces:**
- Consumes: `card`, `mark`, `arrive`, `KINDS`, `reducedMotion` (Task 2); each line's `parent` (Task 3).
- Produces: `tidy(nodes, heights, gap) -> number[]` in `page.js`. `nodes[i]` is `{parent: number | null}` in tree
  order (a parent comes before its children); `heights[i]` is the card's height; the result is each node's top.
  A node with children sits at the middle of the span of its children; siblings are stacked in order with `gap`
  between their spans; a node's span is the larger of its own height and its children's total. Column (the x) is
  the node's depth in the tree and is the caller's business.

- [ ] **Step 1: Write the failing tests** in `page_fns.test.mjs`:

```js
test("a parent sits at the middle of its children", () => {
  const top = tidy([{parent: null}, {parent: 0}, {parent: 0}], [40, 60, 60], 10);
  assert.deepEqual(top, [45, 0, 70]);            // children span 0..130; the parent's middle is at 65
});
test("a tall parent keeps its short only child centred on it", () => {
  assert.deepEqual(tidy([{parent: null}, {parent: 0}], [100, 20], 10), [0, 40]);
});
test("no two cards of one column overlap, whatever the heights", () => {
  const nodes = [{parent: null}, {parent: 0}, {parent: 1}, {parent: 1}, {parent: 0}, {parent: 4}];
  const heights = [30, 300, 20, 20, 30, 500];
  const top = tidy(nodes, heights, 14);
  // depth: 0 | 1,4 | 2,3,5
  for (const column of [[1, 4], [2, 3, 5]])
    for (let i = 1; i < column.length; i++)
      assert.ok(top[column[i]] >= top[column[i - 1]] + heights[column[i - 1]] + 14);
});
test("one node alone is at the top", () => assert.deepEqual(tidy([{parent: null}], [50], 14), [0]));
```

  and in `test_pages.py`: `me.html` holds one media query at `720px` and no other width; it holds no
  `innerHTML`; the list rendering and the graph rendering are built by one function from the same rows (assert the
  page has a single place that reads `session.lines`).
- [ ] **Step 2: Run them; they fail.**
- [ ] **Step 3: Implement `tidy`, then the graph in `me.html`** as the spec's part A and "One look" say. Decisions
  the spec leaves and this plan fixes:
  - One set of card elements per session, in tree order in the document. At 720 px and over they are placed
    absolutely in a stage (left by depth, top by `tidy`) with an SVG of curves behind them; under 720 px the stage
    has no positions and the cards are the indented list. The same elements, so an open box and its words survive
    the change of width, and Tab order is the tree's order in both.
  - The topic is a card of its own at the root, not a line of the data. A session with no line shows the present
    note and no stage.
  - A card is a `div` with `role="button"`, `tabindex="0"`, `aria-expanded`; Enter and Space open it. Opening shows
    "You said: …" (`row.said`) and, while `session.open`, the "Not quite" control and its box. The box and the
    control do not toggle the card.
  - Marks: an open card's words get `mark(words, "underline")`; a card whose box is open gets `mark(card, "box")`,
    removed when the box is closed. After the check is sent the marks stay and the controls are disabled, as today.
  - The curves are `path` elements with `pathLength="1"`, one per card with a parent, in the child's `--tone`,
    `aria-hidden` on the SVG. They draw once over `--t-draw` when the stage first appears; a re-layout redraws them
    already drawn. Cards move to new places over `--t-arrive`.
  - Positions are set from the script through the element's style object (`node.style.left = …`), which the
    policy allows; never through a `style` attribute in markup or `setAttribute("style", …)`, which it blocks.
  - Layout runs after the first render, after fonts are ready, on resize (through `requestAnimationFrame`, once
    per frame) and whenever a card opens or closes.
  - What is posted to `/check` is built exactly as today (`{topic, nth, shown, not_quite: [{line, instead}]}`),
    `line` being the row's place in `session.lines`.
- [ ] **Step 4: Run the tests and the fast suite; all pass.**
- [ ] **Step 5: Look at it.** With the test fixture's site (or the invented data of the last run through the
  controller), render `/me/<token>` in headless Chrome at 1400 px and at 400 px wide, light and dark
  (`--force-dark-mode`), and with a view holding one unbroken 200-character word and a 600-character statement.
  Save the screenshots in the ledger folder and name them in the report. No card overlaps another; no horizontal
  scroll of the page itself (the stage scrolls inside its panel).
- [ ] **Step 6: Commit** (`feat(web): my view as a graph of the person's statements`).

### Task 5: The interview page on the shared look

**Files:**
- Modify: `src/construction_games/web/interview.html`
- Test: `tests/web/test_pages.py`

**Interfaces:**
- Consumes: `mark`, `arrive`, `waiting` (Task 2).

- [ ] **Step 1: Write the failing tests** in `test_pages.py`: `interview.html` calls `arrive(` on the thread once,
  `waiting(` where a question is awaited and `mark(` with `"highlight"` on the carried words; it holds no
  `mark.carried` rule of its own any more; the composer's row is a grid with a named empty area `mic` beside the
  send button (room for voice; no button is added).
- [ ] **Step 2: Run them; they fail.**
- [ ] **Step 3: Implement** the spec's part C: turns settle as they arrive and the thread stays scrolled to the
  newest; the three-dot indicator stands in the thread from the moment an answer is sent until the question
  arrives or a notice is shown, with "The interviewer is thinking" for screen readers; the quoted words are wrapped
  in a `span` and highlighted once when the question appears (earlier questions keep their marks, already drawn).
  The send button stays disabled while waiting, as today.
- [ ] **Step 4: Run the tests and the fast suite; all pass.**
- [ ] **Step 5: Commit** (`feat(web): the interview page on the shared look`).

### Task 6: The group page on the shared look

**Files:**
- Modify: `src/construction_games/web/ask.html`, `src/construction_games/agent/answer.py` (and
  `src/construction_games/web/page.css` for what the margin layout needs of colour or movement)
- Test: `tests/web/test_pages.py`, `tests/web/test_server.py`, `tests/agent/`

**Interfaces:**
- Consumes: `card`, `mark`, `arrive`, `waiting` (Task 2).
- Produces: each reading under a record in the answer of `/api/ask` gains `"state"`, the kind of its place (one of
  the seven states), beside `words` and `sentiment`; nothing else of the answer changes. (Ruled after Task 2 found
  that a reading reached the page with no kind, so that a card could neither write nor colour it. A state's name is
  no id. The two tests that pinned the reading's keys and the page's literal `text: reading.words` are changed to
  match, and the report names them.)

- [ ] **Step 1: Write the failing tests**: a reading in the answer of `/api/ask` holds exactly `state`, `words` and
  `sentiment`, its `state` being its place's, and still no pseudonym or id; `ask.html` builds a person's reading
  under a record with `card(`; a
  reading's sentiment is a `.tag` with its word as text; the page has one width query (the margin layout, at
  `1000px`); it calls `waiting(` while a question is out and `arrive(` on the answer; it still holds no list of
  questions that can be asked (the existing test stays).
- [ ] **Step 2: Run them; they fail.**
- [ ] **Step 3: Implement** the spec's part D without the grid (Task 7): at 1000 px and over, a paragraph and its
  records sit in two columns of one row (the account at reading width, the records beside it, always shown); under
  it, the records stay beneath the paragraph behind the present "records it rests on" control. Focusing or hovering
  a record brackets its paragraph (`mark(paragraph, "bracket")`) and the other way round a paragraph underlines its
  records' headings; the mark is removed on leaving. A quotation of a work keeps `quotation(...)`; a person's
  reading is a `card` with the kind of its place, the words, and the sentiment tag. A record with more than 8
  readings shows 8 and a control for the rest.
- [ ] **Step 4: Run the tests and the fast suite; all pass.**
- [ ] **Step 5: Commit** (`feat(web): the group's account with its evidence beside it`).

### Task 7: The map of what the group covered

**Files:**
- Modify: `src/construction_games/analysis/snapshot.py`, `src/construction_games/study.py` (the report's "Places"
  lines use the new function), `src/construction_games/web/server.py`, `src/construction_games/web/ask.html`,
  `src/construction_games/web/page.js`
- Test: `tests/analysis/test_snapshot.py`, `tests/web/test_server.py`, `tests/web/page_fns.test.mjs`

**Interfaces:**
- Produces:
  - `snapshot.places(snapshot: Snapshot) -> dict[str, dict[str, int]]`: for each topic of `TOPICS`, for each state
    of `STATES`, how many people hold a reading there (`Table.spoke_here`).
  - `GET /api/map` -> `200 {"topics": [...], "states": [...], "people": {topic: {state: n}}, "thick": 2}`; with no
    analysis yet, `200 {"notice": "The material has not been analysed yet."}` as the page's other calls say it.
    No token, as `/ask`. Counts only.
  - `questionFor(state, topic) -> string` in `page.js`, with exactly these sentences (`{topic}` filled in):
    meaning "What does {topic} mean to the group?"; position "Where do people stand on {topic}?"; reason "What
    reasons do people give for where they stand on {topic}?"; objection "What do people say against {topic}?";
    example "What examples do people give about {topic}?"; condition "Under what conditions do people accept
    {topic}?"; link "What do people link {topic} to?".

- [ ] **Step 1: Write the failing tests**: `places` over a small table gives the counts `study report` prints for
  it, and `report`'s "Places" lines are unchanged for the fixtures that pin them; `GET /api/map` gives every topic
  and state with integer counts and holds no `row-`, no `P1`, no session id and no word of any participant (assert
  against the fixture's texts); it logs one line with the route and status only; `questionFor` returns each of the
  seven sentences above for `"ethereum"`.
- [ ] **Step 2: Run them; they fail.**
- [ ] **Step 3: Implement.** The grid sits above the question box: a `table` with the topics as row headers and the
  seven kinds as column headers, each written in its words and tinted with its `kind-` tone. A cell is a `button`
  holding the count as text and an `aria-label` such as "Decentralization, because: 3 people"; it is shaded by
  class (`thick` at `thick` or more, `thin` at 1, `empty` at 0: three steps of the accent defined in `page.css`),
  and an empty cell is disabled. Pressing a cell puts `questionFor(state, topic)` in the question box and focuses
  it; it does not send.
- [ ] **Step 4: Run the tests and the fast suite; all pass.**
- [ ] **Step 5: Commit** (`feat(web): the map of what the group covered, above the question`).

### Task 8: The three pages side by side

Done by the controller, with one implementer for what the look turns up.

**Files:**
- Modify: only what the look turns up, in the files of Tasks 2 and 4 to 7.

- [ ] **Step 1: Run everything**: the fast suite; the node tests; the engine set with the dry run
  (`MK_DATA_DIR=/home/at0x/Vaults/Bonfires/construction-games/.tools/mk-data MK_TURN_SPACY_MODEL=en_core_web_sm
  python -m pytest -q -m needs_fcg`, port 9771 free before and after).
- [ ] **Step 2: Screenshots** of the three pages on the invented data of the last real run, each at 1400 px and
  400 px wide, light and dark: twelve images in the ledger folder, plus my view and the interview under reduced
  motion (`--force-prefers-reduced-motion`).
- [ ] **Step 3: Check them against "One look"**, item by item: one palette of kinds on all three pages; the same
  mark, stroke and ink wherever words are picked up; the same card on my view and under a record; the same waiting
  indicator; nothing moving under reduced motion; no Content Security Policy violation in any console.
- [ ] **Step 4: One fix round** for what differs, then the same checks again on what changed.
- [ ] **Step 5: Show the operator** the three pages on the local server before the branch is called done.

---

## Coverage of the spec

One look: Tasks 1, 2 and 8. A (my view as a graph): Tasks 3 and 4. B (a statement appears once): Task 3. C (the
interview page): Task 5. D (the group page): Tasks 6 and 7. E (libraries): Task 1. Order of work: the task order.
Checks: each task's tests, and Task 8. Voice is outside this plan, as the spec says.
