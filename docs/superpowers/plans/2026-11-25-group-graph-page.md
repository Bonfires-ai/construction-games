# The Group Page as a Graph — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan
> task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The group page becomes one surface: a graph of the ideas the group holds beside one panel; all three pages
take one dark terminal look and one header.

**Architecture:** One new read on the standard-library server (`GET /api/graph`, built from the snapshot alone), one
field added to `/api/ask`'s records, and the group page reworked on the tree layout a person's own view already uses.
The look is the shared tokens of `page.css`; the header is one function of `page.js`.

**Tech stack:** Python 3.12 standard library server; plain HTML, CSS and JavaScript with no build step; vendored
single-file libraries put inline by the server and allowed by hash; `pytest` and `node --test`.

**Spec:** `docs/superpowers/specs/2026-11-25-group-graph-page-design.md` (binding; read it first).

## Global Constraints

- No request to another origin at run time, no build step, no framework. Every page's policy allows its own inline
  script and style by sha256 and nothing else (`server.csp_for`); nothing may need `eval`, an inline handler, or a
  remote font. Fonts: the system's monospace stack only.
- Nothing the server sends for the graph holds a name, pseudonym (`P1`…), person id, row id (`row-1`…), token,
  session id, codes key, or a category's own id. Node ids are opaque hashes. Logs are counts and types only.
- A person's words and a category's label reach the page as text (`textContent`), never as markup.
- Every text colour reaches 4.5:1 against the background it sits on (both `--bg` and `--panel`). With
  `prefers-reduced-motion: reduce` nothing moves. A text effect ends within 600 ms.
- The page never scrolls sideways, at 1400 px or at 400 px.
- A graph drawn twice from the same data is the same graph: order comes from the data (topics in `TOPICS` order,
  kinds in `STATES` order, then label), never from a hash order or from time.
- Glitched Writer is used with `html` and `letterize` off, only on an element holding plain text and no child
  element. Never on the account's paragraphs.
- No analysis, no kernel and no model code changes. `interview.html` and `me.html` keep their structure.
- Vendored files are never edited. `vendor/README.md` already lists what is vendored.

## Review Focus

1. A node whose label or a reading whose words hold markup (`<img src=x onerror=…>`, `</script>`): shown as text,
   through the decode effect too.
2. No analysis yet, or an analysis with no category at all: the page says so and still takes a question; no error.
3. A category held under two positions, or a child whose parent has no category: drawn once (under the parent
   most people hold it under, with a secondary edge from each other parent), or at the topic's own level when it has
   no parent; never lost, never drawn twice.
4. One person only (holders 1 of 1), and a place with only uncategorised statements: drawn, counts written out.
5. A tab with no remembered token on `/ask`, and a remembered token that no longer exists: the header shows "The
   group" alone in the first case and links that lead to the server's ordinary "not found" page in the second; no
   token is ever written into a log line or sent with `/api/graph` or `/api/ask`.

---

### Task 1: The graph read on the server

**Files:**
- Create: `src/construction_games/analysis/graph.py`, `tests/analysis/test_graph.py`
- Modify: `src/construction_games/web/server.py` (route and `ask`'s records), `src/construction_games/agent/answer.py`
  (only to give `_shown` a public name if `graph.py` uses it), `tests/web/test_server.py`

**Interfaces:**
- Consumes: `analysis.snapshot.Snapshot` (`table`, `categories`, `readings`, `findings`), `analysis.table.Table`
  (`columns`, `holders(column)`, `spoke_here(place)`, `edges`, `uncategorised`), `agent.answer._shown(reading)` (the
  shape a record's reading has on the page: `state`, `words`, `sentiment`, and `argument` when it is not bare),
  `web.server.THICK`, `interview` constants `TOPICS` and `STATES`.
- Produces:
  - `analysis.graph.node_id(column: Column) -> str`: `"n-"` + the first 12 hex characters of the sha256 of the
    column's three parts joined by `"\x1f"`.
  - `analysis.graph.group_graph(snapshot: Snapshot) -> dict[str, object]` with exactly these keys:
    - `"topics"`: `list(TOPICS)`.
    - `"states"`: `list(STATES)`.
    - `"nodes"`: one dict per column of the table, sorted by (topic's place in `TOPICS`, state's place in `STATES`,
      label, id): `{"id", "topic", "kind", "label", "holders", "said"}`; `kind` is the column's state, `label` the
      category's label, `holders` `len(table.holders(column))`, `said` the readings of `snapshot.readings` whose
      (topic, state, category) is the column, each as `_shown` gives it, in the snapshot's order.
    - `"edges"`: `[{"parent", "child", "holders"}]`, one per distinct (parent column, child column) of
      `table.edges`, `holders` the number of distinct rows with that edge, sorted by (parent id, child id); both
      ends are node ids of `nodes`.
    - `"other"`: `[{"topic", "kind", "count", "said"}]`, one per place with counted statements that have no
      category, `count` their number, `said` their readings as above (a reading of `snapshot.readings` with no
      category at that place), in (topic, state) order.
    - `"spoke"`: `{topic: number of distinct rows that filled any place of the topic}`.
    - `"thick"`: `THICK`.
  - `GET /api/graph` → `200` and `group_graph(snapshot)`; with no analysis `200` and `{"notice": NOT_ANALYSED}`
    (as `/api/map` does today).
  - `POST /api/ask`: the reply gains `"nodes"`, a list parallel to its `references`, `sentences` and `readings`
    (as built in Task 1): `nodes[i]` is the sorted distinct `node_id` of the columns of record i's finding's `cells`.
  - `/api/map` and `snapshot.places` stay in this task (Task 3 removes the page's use of the route).

- [ ] **Step 1: Write the failing tests** in `tests/analysis/test_graph.py`, on a table built by the helpers the
  existing snapshot and findings tests use (made-up sentences only):
  - `test_a_node_per_column_with_its_label_holders_and_what_was_said`
  - `test_edges_count_the_people_who_hold_a_child_under_a_parent_once_each`
  - `test_statements_with_no_category_are_one_other_entry_per_place`
  - `test_the_graph_is_the_same_whatever_order_the_table_was_built_in`
  - `test_nothing_in_the_graph_names_anyone`: `json.dumps(group_graph(s))` holds no row name, no pseudonym, no
    session id, no codes key and no category id of the snapshot it was made from.
  - `test_a_snapshot_with_no_category_gives_no_node_and_no_error`
  and in `tests/web/test_server.py`:
  - `test_the_graph_route_serves_the_snapshot_and_says_so_when_there_is_no_analysis`
  - `test_a_record_names_the_nodes_it_counts` (every id in a record's `nodes` is an id of `/api/graph`'s `nodes`).
- [ ] **Step 2:** Run them; they fail because `analysis.graph` does not exist.
- [ ] **Step 3:** Implement `graph.py`, the route and the records' `nodes`.
- [ ] **Step 4:** `.venv/bin/python -m pytest tests/analysis/test_graph.py tests/web/test_server.py tests/agent -q -m "not needs_fcg"` passes.
- [ ] **Step 5:** `ruff format` + `ruff check` + `basedpyright` on the touched files; commit.

### Task 2: One look and one header on all three pages

**Files:**
- Modify: `src/construction_games/web/page.css`, `src/construction_games/web/page.js`,
  `src/construction_games/web/ask.html`, `src/construction_games/web/me.html`,
  `src/construction_games/web/interview.html`, `tests/web/test_pages.py`, `tests/web/page_fns.test.mjs`
- Create: `tests/web/test_contrast.py`

**Interfaces:**
- Produces:
  - `page.css` tokens, dark only (`color-scheme: dark`; the light values and any `prefers-color-scheme` block go):
    the existing token NAMES stay (`--bg`, `--panel`, `--ink`, `--soft`, `--line`, `--edge`, `--accent`,
    `--accent-ink`, `--accent-soft`, the seven kinds, the four sentiments, the three shades) with new values; new
    tokens `--mono` (the system monospace stack) and `--glow`. Body text in `--mono`; `--radius: 0`; one-pixel
    borders. A faint scanline overlay on the page and a dot grid behind `.graph`, both plain CSS, both removed
    under `prefers-contrast: more`; no animation of either.
  - `page.js`: `function header(here, token)` returning the `nav` element (accessible name "Pages"): the study's
    name, then links "The group" (`/ask`), "Your view" (`/me/<token>`), "Interview" (`/s/<token>`), the one whose
    key is `here` (`"group" | "mine" | "interview"`) carrying `aria-current="page"`; the two personal links only
    when `token` is a non-empty string. `function remembered()` returns the tab's token or `""`, and
    `function remember(token)` stores it (`sessionStorage`, key `cg-token`; both tolerate storage being
    unavailable). A slot with id `analysed-line` at the bar's right for the analysis line.
  - Each page calls `header(...)` first in its body: `ask.html` with `remembered()`; `me.html` and `interview.html`
    with their own token, after `remember(token)`.
- [ ] **Step 1: Failing tests.** `tests/web/test_contrast.py`: parse `page.css`'s `:root` tokens and assert the WCAG
  contrast ratio (the formula written in the test) is at least 4.5 for `--ink`, `--soft`, `--accent`, each of the
  seven kinds and each of the four sentiments against `--bg` and against `--panel`, for `--accent-ink` against
  `--accent`, and for each shade's text colour against its shade. `page_fns.test.mjs`: `header` marks the current
  page, shows the personal links only with a token, builds its links by `textContent` and `setAttribute` (a token
  holding `"><script>` yields no element but the links); `remembered`/`remember` with a failing storage return `""`
  and do not throw. `test_pages.py`: all three pages as served call `header(` and none holds `prefers-color-scheme`.
- [ ] **Step 2:** Run; they fail.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** `.venv/bin/python -m pytest tests/web -q -m "not needs_fcg"` and `node --test tests/web/page_fns.test.mjs` pass.
- [ ] **Step 5:** `ruff` on the Python touched; commit.

### Task 3: The group page: the graph and its panel

**Files:**
- Modify: `src/construction_games/web/ask.html`, `src/construction_games/web/page.js`,
  `src/construction_games/web/page.css` (only what the graph and panel need), `src/construction_games/web/server.py`
  (remove `/api/map` and its `places` method when nothing else reads them; keep `snapshot.places`, which
  `study report` prints), `tests/web/test_pages.py`, `tests/web/test_server.py`, `tests/web/page_fns.test.mjs`

**Interfaces:**
- Consumes: Task 1's `/api/graph` and the ask reply's `nodes` (parallel to `references`: `nodes[i]` for record i); Task 2's tokens and `header`; `page.js`'s `tidy` and the
  curve drawing of a person's view; `card(row, words)` for a reading's card (kind, words, mark tags, relation lines,
  sentiment); the vendored `GlitchedWriter` global (a classic script: add its marker to `ask.html`).
- Produces, in `page.js` (pure, tested under `node --test`):
  - `function forest(graph)` → the nodes in drawing order, each `{id, parent, depth, kind, label, holders, of,
    said, other, also}`. The data is not a tree (a reason can sit under two positions; a position can sit under a
    meaning), so: a topic is at depth 0 (`of` = `graph.spoke[topic]`); a node is drawn ONCE, under the parent whose
    edge to it has the most holders (ties: the earlier edge in the graph's order), or under its topic when no edge
    names it as a child; `also` lists the ids of its other parents (a secondary edge each: a dashed curve in the
    graph, and in the list a line "also under <label>" that selects the node). Depth follows the data. Each `other`
    entry of the graph is a muted node under its topic (`other: true`, its `id` the entry's own). A parent always
    comes before its children (what `tidy` needs); children keep the graph's order.
  - `function marks(holders, of)` → the string of filled and empty marks for a count (`"●●○"` for 2 of 3; at most
    12 marks, then the number alone carries it).
  - `function lit(nodes)` → the set of node ids an answer's `nodes` lists name.
  - `const SPINNER`: the interval and frames of one spinner of cli-spinners 3.4.0, with the comment the vendor
    README asks for.
  - `function decode(node, text)`: writes `text` into `node` with Glitched Writer (`html: false`,
    `letterize: false`), ending within 600 ms; writes it at once with `textContent` when the library is absent,
    when the reader prefers reduced motion, or when `node` has a child element.
- The page, as the spec's "The page" section says: at 1000 px and over the graph in its scrolling frame at the left
  and the panel, staying in view, at the right, the question box at the panel's top; under 1000 px the question
  box, the graph as an indented list of the same buttons, then the panel's content. A node is a `button`
  (`aria-pressed` for the selected one, its accessible name its kind, label and "n of m people"). Pressing it shows
  its readings in the panel. An answer shows its account and records in the panel, marks the nodes of `lit(answer.nodes)`
  (a class and a visually hidden word, not colour alone), marks a paragraph's or record's nodes while it is pointed
  at or focused, and a pressed lit node brings its record into view. While the agent writes, the spinner turns
  beside "The group's agent is writing" (a live region says it once; the frames are `aria-hidden`).
- The grid of counts and its code (`covered`, `place`, the `.map` styles) go.

- [ ] **Step 1: Failing tests.** `page_fns.test.mjs`: `forest` (the five shapes of Review Focus 3 and 4: a child
  under two parents is drawn once with the other in `also`, a child with no categorised parent, a topic with only uncategorised statements, one person,
  no node at all), `marks`, `lit`, `decode` with a fake library and with none (a string of markup ends as text;
  reduced motion writes at once; an element with a child is written at once). `test_pages.py`: the group page as
  served holds the graph frame, the panel and a `nav`; holds no `.map`; names `glitched-writer.js`'s marker; and
  its policy still allows nothing but hashes. `test_server.py`: `/api/map` is gone (404) if it was removed.
- [ ] **Step 2:** Run; they fail.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** `.venv/bin/python -m pytest tests/web tests/analysis/test_graph.py -q -m "not needs_fcg"` and
  `node --test tests/web/page_fns.test.mjs` pass; the whole suite without the engine passes.
- [ ] **Step 5:** `ruff` on the Python touched; commit.

### Task 4 (the controller's): in a real browser

- [ ] The server on made-up participants; headless Chrome at 1400 and 400 px on `/ask`, a person's view and the
  interview page: no sideways scroll, no console entry, no policy violation; the keyboard reaches every node and the
  panel; pressing a node fills the panel; asking lights nodes; with reduced motion emulated nothing animates.
- [ ] Look at the screenshots. Then restart the operator's local server on the new build.
