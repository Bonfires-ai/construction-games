# The group page as a graph — design

Status: approved by the operator on 2026-11-25 ("ok, also add a header for some navigation"), the libraries with it. Branch `feat/group-graph-page`, from `main` at `3f1126c`.

## Why

The group page (`/ask`) is three separate things stacked up: a grid of counts, a question box, and an account with
record cards beside it. Nothing connects one to the next, and the grid says how much was said, not what. The operator:
"the overall view is disjointed and it doesn't convey much information", and "that grid view is kinda boring". He also
asked for a more cypherpunk feel, using libraries from the list at `webdev.teknium.io`.

## Goals

1. **One surface.** The graph of the group's ideas is the page, with one panel beside it.
2. **The graph shows what the group thinks.** Each topic branches into the ideas people hold (the analysis's
   categories), one node each, with its kind, its label and how many people hold it. A reason, an objection, a
   condition, an example or a link hangs under the position it is about, as the analysis's edges say.
3. **Press a node and read what people said there**, in their words, with the sentiment and the argument tags and
   relation lines the record cards already show. No model call, no wait.
4. **Ask a question and the account is a reading of the graph.** The account appears in the panel; the nodes its
   records count are lit; pointing at a paragraph or a record shows which nodes it rests on, and pressing a lit node
   brings its record into view.
5. **A cypherpunk look**, for the demo's three pages so they stay one thing: a dark terminal, monospace, a phosphor
   accent, square edges, quiet scanlines. Effects only where text arrives.
6. **A phone still works**: under 1000 px the graph is an indented list, as a person's own view already is.
7. **A header to move between the pages** (added by the operator at approval): the same bar on all three.

## Not goals

- No force-directed layout, no free canvas with zoom and pan, no WebGL.
- No new model call and no change to the analysis, the snapshot's contents, the grammar or the kernel.
- The interview page and a person's own view keep their structure; they only take the new look.
- Nothing new is shown about any one person.

## What would make this a failure

- Text that is hard to read: any text under 4.5:1 against its background, or scanlines or glow that blur it.
- Motion that cannot be turned off, or an effect that makes a reader wait: with `prefers-reduced-motion` nothing
  moves, and a text effect ends within about 600 ms (counted from when it is asked for, a wave of labels as a whole).
- A name, pseudonym, person id, row id, token or session id in anything the new route sends.
- The page scrolling sideways at any width.
- A graph that reorders itself when the data has not changed.

## Constraints (as the repository already has them)

- The server is the standard library's; there is no build step and no request to another origin at run time.
- Every page's Content-Security-Policy allows its own inline script and style by hash, nothing else (`csp_for`). A
  library that needs `eval`, an inline handler or a remote font cannot be used.
- Libraries are vendored as single files under `src/construction_games/web/vendor/`, each with its licence file and a
  row in that folder's README, at a pinned version. Each download needs the operator's word.
- Fonts: the system's monospace stack. No font file is downloaded.

## Approaches considered

1. **The graph replaces the grid; nothing else moves.** Smallest, but the page stays three stacked things.
2. **The graph becomes the page**, with one panel for either a pressed node or an asked question. **Chosen** by the
   operator: the account stops being a separate block and becomes a reading of the graph.
3. **A force-directed canvas.** Dropped: a new library, a layout that shifts whenever data changes, and hard to use
   from a keyboard.

## The design

### What the server sends

`GET /api/graph`, from the latest analysis's snapshot alone (with no analysis: the notice the page already shows):

- `topics`: the topics, in their order.
- `nodes`: one per column the table holds (topic, kind, category), each with an opaque `id` (a hash of the column:
  never the category's own id), `topic`, `kind` (one of the seven states), `label` (the category's label), `holders`
  (how many people hold it) and `said`: the readings it counts, each with the kind, the person's words, the sentiment
  and the argument outline, exactly the fields a record's "What people said" carries today.
- `edges`: `parent` and `child` node ids, and how many people have that child under that parent.
- `other`: for each topic and kind, how many counted statements have no category (shown as one muted node, "other
  things said", with their words).
- `spoke`: for each topic, how many people spoke about it (the "of m" a node's count is read against), and `thick`
  (sent, and not read by the page today).
- `analysed`: the line that says when the analysis was made and how many people it covers, for the bar.

Every count is of people (an edge's too); a node's `said` holds every reading the analysis has for it; each `other`
entry has an opaque id of its own, which a record names when it counts statements with no category there.

`POST /api/ask` is as it is, and its reply also carries `nodes`, a list beside `references`: for each record, the ids
of the nodes it counts.

The route the grid used (`/api/map`) goes when nothing else reads it; `study report` prints its own counts.

### The page (`ask.html`)

At 1000 px and over, two columns:

```
┌ the group's ideas ───────────────────┐ ┌ panel ───────────────────┐
│ Decentralization            3 spoke  │ │ > ask the group_    [Ask]│
│  ├─ WHERE PEOPLE STAND               │ │                          │
│  │  Keep data and AI local   ●●●   ◀─┼─┤ the account, or the node │
│  │   ├─ BECAUSE  communities…  ●○○   │ │ you pressed: what people │
│  │   └─ AGAINST  a new elite…  ●○○ ◀─┼─┤ said there, in their     │
│  │  other factors matter more  ●○○   │ │ words                    │
│  └─ WHAT IT MEANS  …                 │ │                          │
│ Ethereum                    2 spoke  │ │                          │
└──────────────────────────────────────┘ └──────────────────────────┘
```

- **The graph** is laid out by the tree code a person's own view already uses (`page.js`, `tidy` and its curves): a
  node's column is its depth (topic, idea, what hangs under it), its place is fixed by the data's order, and a curve
  joins it to its parent. A node is a button: its kind in the kind's colour, its label, and its holders as filled and
  empty marks with the number written beside them (the shade is never the only sign). The graph scrolls inside its
  frame; the page never scrolls sideways.
- **The panel** stays in view beside the graph. The question box is at its top. Below it is whichever the reader did
  last: a pressed node's readings, or an asked question's account with its records. A record keeps "What people
  said" and "How it was read" as they are.
- **Linking.** A node is lit when a record the panel shows counts it (a record the agent was given but no paragraph
  cites lights nothing: a lit node always leads to a record). Pointing at, or moving the keyboard's focus to, a
  paragraph or a record marks its nodes; pressing a lit node opens the set that holds its record and brings the record
  into view. A pressed node is marked as selected and named to a screen reader as such, and a hidden live line says
  what the panel now shows.
- **Records.** A paragraph's records are closed until asked for, at every width ("The n records it rests on").
- **A node drawn once.** The data is not a tree: an idea can be held under several parents. It is drawn once, under the
  parent most people hold it under (a tie: the parent that comes first in the graph's order), with a dashed curve from
  each other parent; in the list, an "also under" line that selects that parent.
- **Under 1000 px**: the question box, then the graph as an indented list of the same buttons, then the panel's
  content, which is brought into view when a node is pressed or an answer arrives. A press moves the keyboard's focus
  to the panel's title line, and "Back to the graph" returns it to the node pressed. At 1000 px and over the focus
  stays on the node and the panel is a tab stop.

### The header (all three pages)

One bar at the top of every page, the same on each: the study's name at the left, then the pages a reader can go to,
the one they are on marked as current (`aria-current="page"`), and at the right the line that says when the analysis
was made and how many people it covers (where the page has it). The links:

- **The group** (`/ask`): always.
- **Your view** and **Interview**: a person's own pages, which need their token. A page opened with a token shows
  both, and remembers the token for this tab alone (`sessionStorage`: this tab's, never sent anywhere, never logged;
  a browser that restores a closed tab restores it too). The group page shows them only when this tab remembers one;
  otherwise it shows "The group" alone. A remembered value that is not a token's shape (32 hex characters) is ignored.
- **While an interview is open, its bar offers no other page**: reading what others said in the middle of one's own
  interview could shape the answers, and a person's own view leads to the group's page. Both links appear there once
  the interview has ended. This is a nudge, not a wall: an address can still be typed.

Known limit: on a shared device, a tab that last opened one person's link shows that person's two links on the group
page to whoever uses the tab next.

The bar is a `nav` with a name; it wraps onto a second line on a narrow screen and never scrolls the page sideways.

### The look (`page.css`, all three pages)

One dark palette in the tokens the pages already share: near-black background, a soft phosphor ink for running text,
a bright phosphor accent, the seven kinds and four sentiments remapped to colours that each reach 4.5:1 on the new
background and panel. Everything is set in the system's monospace stack, corners are square, borders are one pixel
(a rule that carries a kind's colour or sets a quotation apart keeps its width: a card's edge, a quotation's rule).
A disabled control stays readable (4.5:1). A
dot grid sits behind the graph and scanlines over the page, both plain CSS, both faint, both off under
`prefers-contrast: more`. There is no light variant.

### Libraries (each needs the operator's word before it is downloaded)

From the list (about 160 of its 425 entries could be read; its "Data" family, where a graph library would be, would
not load), all plain JavaScript or CSS under the MIT licence:

| Library | Version | Used for |
|---|---|---|
| Glitched Writer | 2.0.29 | text that decodes as it arrives: a node's label the first time the graph is drawn, the panel's title line, a notice (never the account's paragraphs, which hold quotations) |
| cli-spinners | 3.4.0 | the frames of one terminal spinner, shown while the agent writes (only those frames are vendored) |

Written in plain CSS, with no library: the scanlines, the glow, the dot grid, the box borders, and the character
grid (`the-monospace-web` 0.1.5 was the third pick, taken "only if it loads cleanly": it is not published on the npm
registry and is a whole document stylesheet, so its grid is written in the page's own tokens instead).

Fetched 2026-11-25, integrity checked against the registry: `glitched-writer` 2.0.29 (`lib/index.min.js`, a plain
script that defines the global `GlitchedWriter`; no `eval`, no style of its own) and `cli-spinners` 3.4.0 (data: the
frames of one spinner are copied into `page.js`). Glitched Writer can write text as markup when its `html` or
`letterize` option is on: the pages use it with both off, and only on an element that holds plain text and no child
element (a label, a heading, a notice), never on the account's paragraphs, which hold quotations. A test holds that
a string of markup given to the effect ends up as text.

Looked at and not taken: `crt-terminal` (needs React), PowerGlitch (a glitch on a card someone is reading),
`glyphcss`, `textmode.js` and the Matrix rain (decoration on a canvas, some of it WebGL), `tsParticles`.

Rough Notation and auto-animate stay as they are used today.

## How it is checked

- The route: tests that it holds no name, id, token or session, that its counts agree with the table, and that with
  no analysis it gives the notice.
- The page's pure functions under `node --test`, and the policy's hashes.
- In a real browser at 1400 and 400 px, on made-up participants: no sideways scroll, no console entry, no policy
  violation, the keyboard reaches every node and the panel, and with reduced motion nothing moves.
- Contrast measured from the tokens for every text colour on both backgrounds (the last unit did not measure it).

## Left to the builder

The palette's exact values within the contrast rule; a node's size; which spinner; the effects' timings within the
600 ms bound; whether `/api/map` has another reader.

## Calls made in writing this up, for the operator to check

1. The new look applies to all three pages, not only the group page, so the demo does not become disjointed again.
2. Dark only: the light variant goes.
3. The grid of counts goes; its numbers are in the graph (each node's holders, each topic's "n spoke").
4. A node's readings travel in the one graph request, so pressing a node costs nothing and waits for nothing.
5. Node ids are opaque hashes, as construction ids already are on this page.
6. The builder check was done by the author reading the design as a builder, not by a second agent.
7. The header's links to a person's own pages rest on the tab remembering their token; the group page has no other
   way to know who is looking, and must not.
