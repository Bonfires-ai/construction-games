# The three pages, made easier to read and nicer to use

Design, 2026-11-24. Status: approved by the operator on 2026-11-24, with one change, made below: "lets make it a
unified plan for the graph and the libraries we picked so we have a cohesive look". Nothing here is built.

## Why

The operator served the study locally, did an interview and looked at the result. Two things came back: "make the
experience more appealing", with libraries picked from the catalogue at https://webdev.teknium.io/, and "the my view
part might be better displayed as a graph its not easy to understand as its currently displayed". A mock-up of my view
as a graph was shown and approved ("yeah that looks much better").

The audience is the same as for the rest of the demo: the team, internally. The standing words still hold: fluid and
simple; functionally elegant; not a rabbit hole.

## Goals

1. **My view is a graph.** A person sees what was understood of them as a map of their own statements, with what
   belongs to what drawn as lines, and can still say "not quite" on any of them.
2. **A statement appears once.** Two readings of the same words in the same place are one card, as the analysis
   already counts them.
3. **The interview feels alive.** Turns arrive smoothly, the wait for the interviewer is visible, and the person's own
   words are visibly picked up when a question quotes them.
4. **The group page reads like an account with its evidence beside it,** and shows the map of what the group covered.

## Not goals

- No framework and no build step. The pages stay plain HTML, CSS and JavaScript, served by the Python server.
- No request to another site from any page. A library is copied into the repo and served by our server.
- No voice in this design. Voice (speech in, speech out) is a separate piece waiting on the operator: a key, a
  spending cap and a yes to voice leaving the machine. The interview page keeps room for a microphone button.
- No change to what is stored, to the analysis's counting rules (beyond goal 2 in the view), to the interviewer's
  choices, or to the privacy rules: no person id, token, session id or row id reaches a page; logs hold counts only.
- No dark-pattern polish: nothing that hides the "not quite" control or makes the member check feel finished before
  the person pressed the button.

## What must not happen

- A graph that looks good and is harder to correct than the list. Every statement stays reachable by keyboard and by
  touch, and the member check sends exactly what it sends today.
- A page that needs a large screen. On a phone the view must still be usable.
- A pile of libraries. Each one added must do something the page visibly needs.

## Constraints found

- The catalogue lists 462 demos in 23 families; about a quarter are React-only, including every component kit and
  registry. Those are out (first not-goal).
- Every page carries a content security policy that allows only its own inline script and style, by hash
  (`web/server.py`, `csp_for`). The shared `page.css` and `page.js` are put inline when the server starts. A copied
  library can be put inline the same way, which needs no change to the policy. Fonts and images from files would
  need the policy widened; this design uses neither.
- My view's lines come from `interview/recap.lines`, which lists every proposed or confirmed reading. The analysis
  counts statements (`analysis/statements`: readings of one state and one turn whose words overlap are one statement,
  and one of them stands). The two differ, which is why a person sees the same words twice.
- The member check names a line by its place in the list the server showed (`shown`, `not_quite` with a line number).

## Approaches

Three directions were laid out for the look, and one question for the graph.

**The look.**

1. *Research notebook*: calm paper-and-ink pages; a hand-drawn highlight where words are picked up or quoted; the
   group's account as an essay with its records in the margin. Light, works on phones, and matches what the tool
   does (qualitative coding is highlighting a transcript).
2. *Living map*: the group's understanding as one large interactive picture (a treemap or a network), with the agent
   asked by clicking regions. The most striking, the most work, and a picture of dots or tiles reads worse than
   sentences for this material.
3. *Text-mode*: monospace grid, dithered backgrounds, terminal spinners. Distinctive and cheap, but cold for an
   interview that asks people what they think, and long answers read worse.

Chosen: the first, kept light. The operator approved the mock-up, which uses the pages' present palette and plain
lines; that look stays. This is the controller's call on the two pages the operator has not yet seen restyled, and is
theirs to correct. From the second direction one thing is taken, in its plainest form: the map of what the group
covered, as a grid (part D).

**The graph.**

1. *An argument map*: sentence-length cards laid out as a tree from left to right, joined by lines. Chosen, and
   approved in the mock-up.
2. *A force-directed network* (Sigma.js, cosmos.gl, 3d-force-graph from the catalogue): made for hundreds of dots with
   short labels. A view is about a dozen sentences in a hierarchy; a network would make them harder to read.

## The design

### One look (the operator's change: this comes first, and every page is built on it)

The three pages are one product and are built as one, not page by page with the libraries added afterwards. One
shared layer, in `page.css` and `page.js`, holds everything that makes the look, and each page only uses it:

- **One palette of kinds.** The seven kinds of statement (what it means, where you stand, because, against it, for
  example, when, linked to) have one colour each, in both colour schemes, defined once. The same colour marks a
  kind's card and line in my view, its column in the group's grid, and its tag wherever a statement is shown under
  the group's account. The kind is always written as well.
- **One hand-drawn mark** (Rough Notation), with one stroke width, one ink colour per meaning and one drawing speed,
  wrapped in one helper. It means "these words were picked up" everywhere it appears:
  - in the interview, a highlight on the person's words when a question quotes them;
  - in my view, an underline on a card's words while it is open, and a struck box round a card the person has
    marked "not quite";
  - on the group page, a bracket on the paragraph a record supports and a highlight on a quotation.
- **One way of arriving** (AutoAnimate, one helper, one duration): a new turn in the interview, a new paragraph or
  record on the group page, the list rendering of my view when a card opens. The graph's cards move to their new
  places with the same duration and easing.
- **One way of drawing a line**: the graph's lines and the hand-drawn marks draw themselves once, at the same speed.
- **One way of waiting**: the same three-dot indicator on the interview and the group page.
- **One card.** The card of my view (a kind in small capitals, the person's words in quotation marks, the kind's
  colour on its left edge) is the same component that shows a person's statement under a record on the group page.
- **One rule for motion**: under reduced motion nothing moves or draws; everything is shown in its final state.

A page adds layout of its own (the thread, the graph, the essay with its margin) and nothing else: no colour, mark
or movement that the shared layer does not define.

### A. My view as a graph

- **Shape.** One graph per topic. The topic is the root, on the left. "What it means" and "Where you stand" hang
  from the topic. A reason, an objection, a condition and a link hang from the position they belong to. An example
  hangs from its reason. A statement whose parent is not shown hangs from the topic.
- **Cards.** A card is one statement: the kind of statement in small capitals ("Because", "Against it", "When", "For
  example", "Linked to"), then the person's words in quotation marks. One colour per kind, on the card's left edge
  and on the line that joins it to its parent. Colour is never the only sign: the kind is always written.
- **Opening a card** shows the sentence it was read from ("You said: …") and, while the view is open for a member
  check, a "Not quite" control that opens a box for what the person would say instead. A card with an open box is
  marked with the shared hand-drawn mark (a struck box), and an open card's words are underlined with it. The button under the graph reads "That is my view", or "Send my corrections" once any box is open, as
  today. After sending, the cards are locked, as today.
- **Lines** are drawn as curves from a card to its parent and draw themselves once when the graph first appears
  (not again on a re-layout; never under reduced motion).
- **Layout** is computed in the page from the cards' measured heights (a tidy tree: a parent sits at the middle of
  its children), and again when a card opens or the window changes. No layout library.
- **Small screens.** Under 720 px wide the graph is not shown; the present indented list is, with the same cards'
  content and the same controls. One page, one script, two renderings of the same data.
- **Keyboard and screen readers.** The cards are in the document in tree order, each reachable by Tab, opened by
  Enter or Space, with its kind and words as its name. The lines are decoration (hidden from assistive technology).
- **What the server sends.** Each line gains `parent`: the place in the list of the line it hangs from, or null for
  the topic. The page does not work parents out from depth. `depth` stays for the list rendering.
- **Other parts of the page stay**: the corrections not yet read ("Instead of … you wrote"), the "not analysed yet"
  line, the notices.

### B. A statement appears once

- A person's view lists statements, not readings: where the analysis treats several readings as one statement
  (same state, same turn, overlapping words), the view shows one line, the reading that stands for it.
- A reply to that line is a reply to the statement: "not quite" withdraws every reading in it, and "that is my view"
  confirms the one that stands. Otherwise a rival of a corrected line would come back at the next analysis without
  ever having been shown.
- Readings of the same sentence in two different places (one sentence read as a meaning and as a reason) stay two
  cards. That can be right, and when it is not, the member check is where the person says so.
- Left to the builder: where the rule lives so that `interview/` does not import `analysis/` in a circle, and how
  the member check's line numbers map onto statements. If "a reply applies to every reading of the statement" cannot
  be done without changing the fold in `interview/state.py`, stop and say so before building it.

### C. The interview page

- **Turns arrive** with a short settle (AutoAnimate on the thread), and the thread keeps itself scrolled to the
  newest turn.
- **Waiting.** While the interviewer is choosing its question (4 to 8 seconds), a quiet three-dot indicator stands
  where the question will appear, with "The interviewer is thinking" for screen readers. CSS only.
- **Picked-up words.** When a question quotes the person, the quoted words get a hand-drawn highlight that draws
  itself once (Rough Notation), in place of today's flat mark. Under reduced motion it is shown already drawn.
- **Room for voice**: the composer's row leaves a place for a microphone button beside Send. Not built here.
- Everything else stays: the sticky composer, "That's all from me" with its confirmation, the end state with the
  link to my view.

### D. The group page

- **The account as an essay with its evidence beside it.** On a wide screen each paragraph has its records in the
  margin beside it (a margin-note layout written in our own CSS; the catalogue's Tufte CSS is the model, not a
  dependency, because its package is mostly fonts). On a narrow screen the records stay under the paragraph, opened
  on request, as today.
- **People's words and the works' passages** keep their present forms (a reading with its sentiment; a quotation
  with its work). A reading's sentiment is a small written tag, coloured, not a colour alone.
- **Hovering or focusing a record** highlights the paragraph it supports, and the other way round (Rough Notation
  bracket or underline).
- **The map of what the group covered**, above the question box: a grid, topics down and the seven places across
  (what it means, where people stand, because, against it, for example, when, linked to). Each cell says how many
  people hold a reading there and is shaded thick, thin or empty, as `study report` prints it. Pressing a cell puts
  a question about that place and topic in the box (it does not send it). Counts only. It needs one new read-only
  route that serves these counts from the analysis snapshot.
- **Waiting and arriving** as on the interview page.

### E. Libraries

Taken from the catalogue, copied into the repo under `src/construction_games/web/vendor/`, each with its licence file
and its version written in a short `vendor/README.md`, and put inline into the pages that use it:

| Library | Used for | Licence | Notes |
|---|---|---|---|
| Rough Notation 0.5.1 | highlights and brackets (C, D) | MIT | no dependencies |
| AutoAnimate 0.11.0 | turns and records arriving (C, D) | MIT | no dependencies; ships as an ES module |

Not taken, with the reason: Rough.js (the operator liked the graph's plain lines; the hand-drawn element of the look
is the mark, not the lines), LDRS (one loader is a few lines of CSS), NumberFlow (little to count on these pages), chart.xkcd (no chart is
needed once the grid exists), Tufte CSS (see D), the network and treemap libraries (see Approaches).

Licences and sizes were read from the npm registry on 2026-11-24; which build file of each works as a plain inline
script was not checked and is the builder's first step. If a library cannot be used without a build step, the
builder drops it and does the effect in CSS, and says so. Copying a library in means downloading its package: the
controller asks the operator before fetching.

## Order of work

One plan, in this order: the two libraries copied in and proved to load under the pages' policy; the shared layer
("One look") with the three pages moved onto it without changing what they do; then A with B (the view the operator
asked for, and the rule that makes it honest), C and D, each built only from the shared layer; then one look at all
three pages side by side for consistency. The pages are released together, so that no page is left in the old
look.

## Checks

- The pages' existing tests keep passing; the policy test still finds no request to another origin and every inline
  script and style allowed by hash.
- My view: the graph and the list render the same statements in the same order; a member check sent from the graph
  writes what the list would have written; a statement with two overlapping readings shows once and a "not quite" on
  it withdraws both.
- A look in a real browser, wide and narrow, light and dark, with reduced motion on and off, on the invented data of
  the last real run.

## What is left to the builder

The exact colours per kind in both colour schemes (contrast of at least 3:1 for edges and 4.5:1 for text), the
spacing, the wording of the new screen-reader labels, how the grid is shaded, and the file layout under `vendor/`.

## The mock-up

`.superpowers/sdd/2026-11-18-qualitative-interview-grammar/mockups/my-view-graph.template.html` (not in git; a
throwaway). It shows part A's shape, cards, lines and opening; it works parents out from depth, has no list
fallback and sends nothing.
