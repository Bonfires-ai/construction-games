"use strict";

/* What the three pages share. Every piece of text goes in with textContent (or as a text node). */

const TRY_AGAIN = "Try again in a moment";
/* what a page says when what was written is over the size the server takes (413): trying again cannot help */
const TOO_LONG = "That is too long to send. Please shorten what you wrote and send it again.";

/* the short word a line of a person's tree is shown under */
const STATE_WORDS = {
  meaning: "What it means",
  position: "Where you stand",
  reason: "Because",
  objection: "Against it",
  example: "For example",
  condition: "When",
  link: "Linked to",
};
/* the same on the group page, which speaks of the people interviewed and not to one of them */
const GROUP_WORDS = { ...STATE_WORDS, position: "Where people stand" };

function el(tag, options, ...children) {
  const node = document.createElement(tag);
  const given = options || {};
  if (given.className) node.className = given.className;
  if (given.text !== undefined) node.textContent = given.text;
  for (const [name, value] of Object.entries(given.attrs || {})) node.setAttribute(name, value);
  for (const child of children) if (child !== null && child !== undefined) node.append(child);
  return node;
}

/* the token at the end of the page's path */
function tokenOfPage() {
  const parts = location.pathname.split("/").filter(Boolean);
  return parts.length ? parts[parts.length - 1] : "";
}

/* -- the bar at the top of every page (its style is in page.css: .bar) ------------------------------------------- */

/* what the bar calls the study, at its left */
const STUDY = "interview study";
/* the pages a reader can go to, in order, each by the key a page names itself with: the group's, always; a person's
   own two, which need their token */
const BAR_PAGES = [
  { here: "group", text: "The group", path: () => "/ask" },
  { here: "mine", text: "Your view", path: (token) => "/me/" + encodeURIComponent(token) },
  { here: "interview", text: "Interview", path: (token) => "/s/" + encodeURIComponent(token) },
];
/* the key a tab keeps a person's token under: sessionStorage, this tab alone, sent nowhere (a browser that restores a
   closed tab restores it too) */
const TOKEN_KEY = "cg-token";
/* a token's shape, as the server makes one: 32 lowercase hex characters. Nothing else is remembered or read back. */
const TOKEN_SHAPE = /^[0-9a-f]{32}$/;

/* a piece of decoration (a prompt, a bracket): a span hidden from screen readers */
function decoration(text, className) {
  return el("span", { className: className || "", text, attrs: { "aria-hidden": "true" } });
}

/* the bar, a nav named "Pages": the study's name after a prompt, then a link to each page a reader can go to, the one
   this page is (here: "group", "mine" or "interview") marked as the current page between brackets, a person's own two
   only with their token (a non-empty string), the group's always; with options.alone (an interview that is still
   open) this page alone and no other, so that no link leads, in one step or two, to what others said. Then the slot
   at its right for the line of the analysis (#analysed-line, empty until a page fills it). It
   fills the page's own bar element (#pages) when the page holds one, so nothing moves, and returns it; else it makes
   one. Built by text and attribute alone: a token is one part of a path, escaped, and never markup. */
function header(here, token, options) {
  const alone = Boolean(options && options.alone);
  const known = typeof token === "string" && token !== "";
  const offered = (page) => (alone ? page.here === here : page.here === "group" || known);
  const items = BAR_PAGES.filter(offered).map((page) => {
    const link = el("a", { attrs: { href: page.path(token) } });
    if (page.here === here) {
      link.setAttribute("aria-current", "page");
      link.append(decoration("["), page.text, decoration("]"));
    } else {
      link.textContent = page.text;
    }
    return el("li", {}, link);
  });
  const nav = document.getElementById("pages") || el("nav", { attrs: { id: "pages" } });
  nav.className = "bar";
  nav.setAttribute("aria-label", "Pages");
  nav.replaceChildren(
    el("span", { className: "study" }, decoration("> ", "prompt"), STUDY),
    el("ul", {}, ...items),
    el("p", { className: "analysed", attrs: { id: "analysed-line" } }));
  return nav;
}

/* the token this tab remembers, or "" when it remembers none, holds something that is not a token's shape, or its
   storage cannot be read (a private window, storage turned off) */
function remembered() {
  try {
    const found = window.sessionStorage.getItem(TOKEN_KEY);
    return typeof found === "string" && TOKEN_SHAPE.test(found) ? found : "";
  } catch (error) {
    return "";
  }
}

/* this tab remembers token (a token's shape; anything else leaves what it holds as it is); where its storage cannot
   be written, it simply remembers nothing */
function remember(token) {
  if (typeof token !== "string" || !TOKEN_SHAPE.test(token)) return;
  try {
    window.sessionStorage.setItem(TOKEN_KEY, token);
  } catch (error) {
    /* nothing is remembered */
  }
}

/* a JSON request to this server: {status, data}; status 0 when it could not be reached */
async function call(method, url, body) {
  const init = { method, cache: "no-store", credentials: "same-origin", referrerPolicy: "no-referrer" };
  if (body !== undefined) {
    init.headers = { "Content-Type": "application/json" };
    init.body = JSON.stringify(body);
  }
  try {
    const reply = await fetch(url, init);
    let data = null;
    try { data = await reply.json(); } catch (error) { data = null; }
    return { status: reply.status, data };
  } catch (error) {
    return { status: 0, data: null };
  }
}

function capitalised(text) {
  return text ? text.charAt(0).toUpperCase() + text.slice(1) : "";
}

/* a quotation of a work, set apart: its words, then the work and the passage. The words are a span of their own
   inside the blockquote (.quoted), which a highlight is drawn on: Rough Notation marks each box of its node, and a
   span has one per line, ending with the words, where the block has one, to the column's edge. */
function quotation(text, work, passage) {
  return el("figure", { className: "quotation" },
    el("blockquote", {}, el("span", { className: "quoted", text })),
    el("figcaption", { text: [work, passage].filter(Boolean).join(", ") }));
}

/* how a record of the group page was read (its activation record's entry, and the grammar's hash): the ids of its
   constructions (the forms), then the ids of the argument rows read inside them on a line of their own only when there
   are any (spec 2b), its contributions and the grammar. Opaque ids and counts only, as text. */
function readAs(entry, grammar) {
  const argued = entry.argument_constructions || [];
  return el("dl", {},
    el("dt", { text: "Constructions" }), el("dd", { text: (entry.constructions || []).join(" ") }),
    argued.length ? el("dt", { text: "Argument" }) : null,
    argued.length ? el("dd", { text: argued.join(" ") }) : null,
    el("dt", { text: "Contributions" }), el("dd", { text: String(entry.contributions) }),
    el("dt", { text: "Grammar" }), el("dd", { text: grammar }));
}

/* -- the look: one card, one mark, one way of arriving, a way of waiting (their styles are in page.css) ---------- */

/* the seven kinds of statement, in their order; each has a colour of its own (--<kind>, .kind-<kind> in page.css) */
const KINDS = ["meaning", "position", "reason", "objection", "example", "condition", "link"];

/* one card: a statement, its kind in words over the person's words in quotation marks, in its kind's tone. What it
   was read from (said) and its sentiment are the caller's to show. A kind this page does not know is written as it
   came, with no tone of its own; a card with no kind writes none. The kind's words are those of my view unless the
   page gives its own (the group page: GROUP_WORDS).
   A statement whose argument the analysis kept (row.argument, spec 2f) shows it too: a tag per mark on the statement
   itself beside its kind (the head), and under the words one line per inner relation (relationLines). A statement
   with no mark and no relation is the card it always was, element for element. */
function card(row, words) {
  const kind = KINDS.includes(row.state) ? row.state : "";
  const label = (words || STATE_WORDS)[row.state] || row.state || "";
  const state = label ? el("span", { className: "state", text: label }) : null;
  const said = el("span", { className: "words", text: "“" + row.words + "”" });
  const className = kind ? "card kind-" + kind : "card";
  const argued = argumentOf(row.argument);
  if (!argued) return el("div", { className }, state, said);
  const tags = tagsOf(argued.marks);
  const lines = relationLines(argued.relations, 1, []);
  return el("div", { className },
    tags ? el("span", { className: "head" }, state, tags) : state,
    said,
    lines.length ? el("span", { className: "relations" }, ...lines) : null);
}

/* the words a relation of a statement's argument is shown under, one per kind (spec 2f): the kind's own, never the
   person's connective, in the kind's tone (a relation's kinds are kinds of statement: KINDS) */
const RELATION_WORDS = { reason: "because", condition: "on condition that", objection: "but", example: "for example" };

/* a statement's argument as the server sends it ({marks: [{kind, word}], relations: [{kind, word, words, marks,
   relations}]}), as plain lists: a mark with no word and a relation with no words are left out, and so is anything
   that is not a list or an object. Null when nothing is left: no mark and no relation. */
function argumentOf(given) {
  const listed = (value) => (Array.isArray(value) ? value : []).filter((one) => one && typeof one === "object");
  const text = (value) => (typeof value === "string" ? value : "");
  const marks = (value) => listed(value).filter((one) => text(one.word))
    .map((one) => ({ kind: text(one.kind), word: one.word }));
  const relations = (value) => listed(value).filter((one) => text(one.words))
    .map((one) => ({ kind: text(one.kind), word: text(one.word), words: one.words, marks: marks(one.marks),
      relations: relations(one.relations) }));
  if (!given || typeof given !== "object") return null;
  const found = { marks: marks(given.marks), relations: relations(given.relations) };
  return found.marks.length || found.relations.length ? found : null;
}

/* a tag per mark (the shared .tag), in the order given: "not" for a negation, the person's own word for any other;
   null for none. A mark is no kind of statement, so its tags are not in the card's tone (page.css: .marks). */
function tagsOf(marks) {
  if (!marks.length) return null;
  const tags = [];
  marks.forEach((one, at) => {
    if (at) tags.push(" ");
    tags.push(el("span", { className: "tag", text: one.kind === "negation" ? "not" : one.word }));
  });
  return el("span", { className: "marks" }, ...tags);
}

/* one line per relation, each followed by the lines of the relations inside it, one level further in (d1 under the
   statement's words, then d2, d3 at most): its kind's words in its kind's tone (a kind the page does not know: the
   person's connective, in no tone), its clause in quotation marks, then that clause's own tags */
function relationLines(relations, depth, lines) {
  for (const one of relations) {
    const known = Object.hasOwn(RELATION_WORDS, one.kind);
    const tags = tagsOf(one.marks);
    lines.push(el("span", { className: "relation d" + Math.min(depth, 3) + (known ? " kind-" + one.kind : "") },
      el("span", { className: "lead", text: known ? RELATION_WORDS[one.kind] : one.word || one.kind }),
      " ",
      el("span", { className: "clause", text: "“" + one.words + "”" }),
      tags ? " " : null,
      tags));
    relationLines(one.relations, depth + 1, lines);
  }
  return lines;
}

/* true when the person asked for less motion: then nothing moves or draws, everything is shown as it ends */
function reducedMotion() {
  try {
    return Boolean(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  } catch (error) {
    return false;
  }
}

/* a time as page.css writes it ("700ms", ".2s") in milliseconds; NaN when it is not one */
function millis(text) {
  const found = /^(\d*\.?\d+)(ms|s)$/.exec(String(text).trim());
  return found ? Number(found[1]) * (found[2] === "s" ? 1000 : 1) : NaN;
}

/* a time of page.css's (--t-draw, --t-arrive), or the given one when the page has none */
function timeOf(name, otherwise) {
  const found = millis(getComputedStyle(document.documentElement).getPropertyValue(name));
  return Number.isNaN(found) ? otherwise : found;
}

/* a colour (as a custom property gives it: "#397c43", "rgb(57 124 67)", or a name) at the opacity alpha */
function faded(colour, alpha) {
  const text = String(colour).trim();
  const hex = /^#([0-9a-f]{3}|[0-9a-f]{6})$/i.exec(text);
  let parts = null;
  if (hex) {
    const digits = hex[1].length === 3 ? hex[1].replace(/./g, "$&$&") : hex[1];
    parts = [0, 2, 4].map((at) => parseInt(digits.slice(at, at + 2), 16));
  } else {
    const rgb = /^rgba?\(\s*(\d+)[\s,]+(\d+)[\s,]+(\d+)/i.exec(text);
    if (rgb) parts = rgb.slice(1, 4).map(Number);
  }
  if (parts) return "rgba(" + parts.join(", ") + ", " + alpha + ")";
  return "color-mix(in srgb, " + text + " " + Math.round(alpha * 100) + "%, transparent)";
}

/* the hand-drawn mark (Rough Notation), which means "these words were picked up": each style is one of the library's
   types; one stroke width; the ink is the node's tone (the accent when it has none), a highlight's faded so that the
   words over it stay readable (HIGHLIGHT_ALPHA: the person's ink keeps 4.5:1 over it, on the page and on a panel:
   test_contrast.py). A highlight is one pass of the pen, an even band; the other marks are the library's two passes. */
const MARKS = { highlight: "highlight", underline: "underline", box: "box", crossed: "crossed-off", bracket: "bracket" };
const STROKE = 2;
const HIGHLIGHT_ALPHA = 0.25;

/* a mark of the given style on node, to show() and remove(); drawn over --t-draw, already drawn under reduced motion.
   When the library is absent, or throws, the mark is simply not there: the object does nothing and throws nothing.
   The mark is for the eye alone: its svg is hidden from screen readers (it would be an unnamed image), and stays
   hidden when the mark is shown again. Rough Notation (0.5.1) makes that svg once, as the mark is made, and only for
   a node that has a parent: just before the node for a highlight, just after it for the other types; showing the mark
   again redraws it in the same svg. */
function mark(node, style) {
  const none = { show() {}, remove() {} };
  try {
    const library = window.RoughNotation;
    if (!library || typeof library.annotate !== "function" || !Object.hasOwn(MARKS, style)) return none;
    const seen = getComputedStyle(node);
    const ink = seen.getPropertyValue("--tone").trim() || seen.getPropertyValue("--accent").trim() || "currentColor";
    const drawn = library.annotate(node, {
      type: MARKS[style],
      color: style === "highlight" ? faded(ink, HIGHLIGHT_ALPHA) : ink,
      strokeWidth: STROKE,
      iterations: style === "highlight" ? 1 : 2,
      animationDuration: timeOf("--t-draw", 700),
      animate: !reducedMotion(),
      multiline: true,
    });
    const unseen = () => {
      try {
        const beside = style === "highlight" ? node.previousElementSibling : node.nextElementSibling;
        if (beside && beside.matches("svg.rough-annotation")) beside.setAttribute("aria-hidden", "true");
      } catch (error) {
        /* the mark keeps working */
      }
    };
    unseen();
    return {
      show() { try { drawn.show(); unseen(); } catch (error) { /* the mark is not there */ } },
      remove() { try { drawn.remove(); } catch (error) { /* it never was */ } },
    };
  } catch (error) {
    return none;
  }
}

/* the parents a page asked to settle (AutoAnimate) before the module scripts ran: AutoAnimate is one, and a module
   script runs after the classic ones, just before DOMContentLoaded, so a page's first call finds no library yet. The
   parents are remembered and settled then; after that a library that is still absent means nothing moves. */
const ARRIVING = { asked: [], open: document.readyState === "loading", settled: new WeakSet() };

function settle(parent) {
  if (ARRIVING.settled.has(parent) || reducedMotion() || typeof window.autoAnimate !== "function") return;
  try {
    window.autoAnimate(parent, {
      duration: timeOf("--t-arrive", 200),
      easing: getComputedStyle(document.documentElement).getPropertyValue("--ease").trim() || "ease-out",
    });
    ARRIVING.settled.add(parent);
  } catch (error) {
    /* nothing moves */
  }
}

/* children added to or moved in parent settle over --t-arrive; nothing moves under reduced motion, when the library
   is absent or when it throws */
function arrive(parent) {
  try {
    if (typeof window.autoAnimate === "function") settle(parent);
    else if (ARRIVING.open) ARRIVING.asked.push(parent);
  } catch (error) {
    /* nothing moves */
  }
}

if (ARRIVING.open) {
  document.addEventListener("DOMContentLoaded", () => {
    ARRIVING.open = false;
    for (const parent of ARRIVING.asked.splice(0)) settle(parent);
  });
}

/* a way of waiting (the interview's): three quiet dots where what is awaited will appear, its words for screen
   readers. The group page waits with a terminal spinner of its own (SPINNER). */
function waiting(text) {
  const dot = () => el("span", { className: "dot", attrs: { "aria-hidden": "true" } });
  return el("span", { className: "wait" }, el("span", { className: "sr", text }), dot(), dot(), dot());
}

/* -- the group's graph (ask.html) -------------------------------------------------------------------------------- */

/* the graph the server sends (/api/graph) as the nodes the page draws, in drawing order, each {id, parent, depth,
   kind, label, holders, of, said, other, also, topic}. A topic that holds anything comes first (depth 0, kind
   "topic", its holders and of the people who spoke on it: graph.spoke), then its ideas, then its other things said.
   The data is not a tree (a reason can stand under two positions, a position under a meaning), so an idea is drawn
   ONCE: under the parent whose edge to it the most people hold (ties: the parent first in the graph's nodes, which
   are in the order of topic, kind and label; never the edges' order, which is that of their hashed ids), or at
   its topic's own level when no edge names it as a child; also lists the ids of its other parents, in the graph's
   nodes' order. An edge counts only between two ideas of one topic, never from an idea to itself. Ideas each of
   which is the other's best parent (a ring) are reached from no topic: the first of the ring in the graph's nodes is
   drawn at the topic's level, the rest under it. A parent always comes before its children (what tidy needs); children keep the graph's order; depth
   follows the data. parent is the place in the list of what a node is drawn under (null for a topic). Each entry of
   graph.other is one muted node at its topic's level (other: true, its id the entry's own, its holders its count:
   the number of readings, not of people). A topic with nothing in it is not drawn: a graph with no node at all gives
   none. */
function forest(graph) {
  const given = graph && typeof graph === "object" ? graph : {};
  const listed = (value) => (Array.isArray(value) ? value : []).filter((one) => one && typeof one === "object");
  const text = (value) => (typeof value === "string" ? value : "");
  const count = (value) => (Number.isInteger(value) && value > 0 ? value : 0);
  const spoke = given.spoke && typeof given.spoke === "object" ? given.spoke : {};
  const ideas = [];
  const byId = new Map();
  const order = new Map();  // each idea's place in the graph's nodes
  for (const one of listed(given.nodes)) {
    if (!text(one.id) || !text(one.topic) || byId.has(one.id)) continue;
    byId.set(one.id, one);
    order.set(one.id, ideas.length);
    ideas.push(one);
  }
  const others = listed(given.other).filter((one) => text(one.id) && text(one.topic) && !byId.has(one.id));
  /* each idea's parents (each once), with the people who hold each */
  const parents = new Map(ideas.map((one) => [one.id, []]));
  for (const edge of listed(given.edges)) {
    const parent = byId.get(edge.parent);
    const child = byId.get(edge.child);
    if (!parent || !child || parent === child || parent.topic !== child.topic) continue;
    const held = parents.get(child.id);
    if (!held.some((one) => one.id === parent.id)) held.push({ id: parent.id, holders: count(edge.holders) });
  }
  const best = new Map();
  for (const [id, held] of parents) {
    let top = null;
    for (const one of held) {
      if (!top || one.holders > top.holders || (one.holders === top.holders && order.get(one.id) < order.get(top.id))) top = one;
    }
    if (top) best.set(id, top.id);
  }
  const children = new Map();
  for (const one of ideas) {
    if (!best.has(one.id)) continue;
    const under = best.get(one.id);
    if (!children.has(under)) children.set(under, []);
    children.get(under).push(one);
  }
  const topics = [];
  for (const topic of [...(Array.isArray(given.topics) ? given.topics : []), ...ideas.map((one) => one.topic),
    ...others.map((one) => one.topic)]) {
    if (text(topic) && !topics.includes(topic)) topics.push(topic);
  }
  const drawn = [];
  const placed = new Map();
  const draw = (one, parent, depth) => {
    if (placed.has(one.id)) return;
    const at = drawn.length;
    placed.set(one.id, at);
    drawn.push({ id: one.id, parent, depth, kind: text(one.kind), label: text(one.label), holders: count(one.holders),
      of: count(spoke[one.topic]), said: listed(one.said), other: false, also: [], topic: one.topic });
    for (const child of children.get(one.id) || []) draw(child, at, depth + 1);
  };
  for (const topic of topics) {
    const mine = ideas.filter((one) => one.topic === topic);
    const theirs = others.filter((one) => one.topic === topic);
    if (!mine.length && !theirs.length) continue;
    const at = drawn.length;
    drawn.push({ id: "topic:" + topic, parent: null, depth: 0, kind: "topic", label: topic, holders: count(spoke[topic]),
      of: count(spoke[topic]), said: [], other: false, also: [], topic });
    for (const one of mine) if (!best.has(one.id)) draw(one, at, 1);
    for (const one of mine) {
      if (placed.has(one.id)) continue;
      const path = [];
      let up = one.id;
      while (up !== undefined && !path.includes(up)) {  // up the best parents to the ring this idea hangs from
        path.push(up);
        up = best.get(up);
      }
      const ring = up === undefined ? [one.id] : path.slice(path.indexOf(up));
      draw(mine.find((other) => ring.includes(other.id)), at, 1);
    }
    for (const one of theirs) {
      drawn.push({ id: one.id, parent: at, depth: 1, kind: text(one.kind), label: "", holders: count(one.count),
        of: count(spoke[topic]), said: listed(one.said), other: true, also: [], topic });
    }
  }
  for (const one of drawn) {
    if (one.depth === 0 || one.other) continue;
    const under = drawn[one.parent].id;
    one.also = parents.get(one.id).map((parent) => parent.id).filter((id) => id !== under)
      .sort((a, b) => order.get(a) - order.get(b));
  }
  return drawn;
}

/* the most people a node's count is drawn for as marks: past it the number written beside them carries it alone */
const MOST_MARKS = 12;

/* how many of the people who spoke on a topic (of) hold a node (holders), as marks: one filled per person who holds
   it, one empty per other person; "" when none spoke, or more than MOST_MARKS did */
function marks(holders, of) {
  const all = Number.isInteger(of) && of > 0 ? of : 0;
  if (all > MOST_MARKS) return "";
  const held = Math.min(all, Number.isInteger(holders) && holders > 0 ? holders : 0);
  return "●".repeat(held) + "○".repeat(all - held);
}

/* the ids of the nodes an answer rests on: what its nodes lists (one list per record) name, once each */
function lit(nodes) {
  const found = new Set();
  for (const listed of Array.isArray(nodes) ? nodes : []) {
    for (const id of Array.isArray(listed) ? listed : []) if (typeof id === "string") found.add(id);
  }
  return found;
}

/* the spinner that turns while the group's agent writes: the "line" spinner of cli-spinners 3.4.0 (MIT,
   vendor/LICENSE-cli-spinners), its interval and frames copied from the package's spinners.json */
const SPINNER = { interval: 130, frames: ["-", "\\", "|", "/"] };

/* the decode effect: short plain text (a node's label, a title line, a notice) arriving as glyphs that settle into
   it, by Glitched Writer (vendor/glitched-writer.js, the global GlitchedWriter), never on a person's words or the
   account's paragraphs. The glyphs are letters, digits and signs that break a line no differently from a letter. At
   its turn the text first stands as glyphs of its own shape (each letter and digit a glyph, everything else as it
   is): in a monospace face it takes the room the text will take, so nothing moves; until then it is left as it is.
   No ghost letters (they would change its length), html and letterize off (the library then writes with textContent
   alone). The library's timings end by about 300 ms of a writer's start. */
const DECODE_GLYPHS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789#@&*=^_~<>";
const DECODE = {
  steps: [2, 4], interval: [25, 50], delay: [0, 100], changeChance: 0.9, ghostChance: 0, maxGhosts: 0,
  oneAtATime: 0, glyphs: DECODE_GLYPHS, glyphsFromText: false, fillSpace: false, mode: "matching", html: false,
  letterize: false, endless: false, fps: 60,
};
/* a decode ends within DECODE_TIME of its call, its wait included, whatever the library does (what a reader waits
   for): it is stopped DECODE_STOP after the call, and the text written on the frame after the writer's last (a writer
   stopped writes its glyphs once more, on its next frame). A decode asked to wait (labels drawn together begin one
   after another) waits DECODE_WAIT at most, so that every writer has most of its time. */
const DECODE_TIME = 600;
const DECODE_STOP = 540;
const DECODE_WAIT = 150;
/* the longest text the effect is for: a longer one (a long question in a title line) is written at once */
const DECODE_LONGEST = 120;
/* the decode under way in each element, so that a second one stops it */
const DECODING = new WeakMap();

/* then, at the next frame the page draws (or soon, where nothing draws) */
function nextFrame(then) {
  if (typeof requestAnimationFrame === "function") requestAnimationFrame(() => then());
  else setTimeout(then, 16);
}

/* text as glyphs of its own shape: each letter and digit a glyph, everything else as it is */
function scrambled(text) {
  return text.replace(/[A-Za-z0-9]/g, (found, at) => DECODE_GLYPHS[(at * 7 + 3) % DECODE_GLYPHS.length]);
}

/* true when node shows text already and no decode is under way in it: writing it again would change nothing */
function shows(node, text) {
  return !DECODING.has(node) && node.textContent === String(text);
}

/* text written into node with the decode effect, its turn after wait ms (at most DECODE_WAIT; node left as it is
   until then); a promise that settles once the text is there, within DECODE_TIME of the call. Written at once, with
   textContent, when the library is absent, when the reader asks for less motion, when node holds an element (the
   effect is for an element of plain text alone) or when the text is longer than DECODE_LONGEST (it is for short
   text). A second decode of the same element stops the first; its text is the one that stays. */
function decode(node, text, wait) {
  const goal = text === undefined || text === null ? "" : String(text);
  const before = DECODING.get(node);
  const turn = { stop: null };
  DECODING.set(node, turn);
  const mine = () => DECODING.get(node) === turn;
  if (before && before.stop) before.stop();
  const library = window.GlitchedWriter;
  if (!library || typeof library.create !== "function" || reducedMotion() || (node.children && node.children.length)
    || goal.length > DECODE_LONGEST) {
    node.textContent = goal;
    if (!before) {
      DECODING.delete(node);
      return Promise.resolve();
    }
    return new Promise((done) => nextFrame(() => nextFrame(() => {  // over the stopped writer's last frame
      if (mine()) {
        node.textContent = goal;
        DECODING.delete(node);
      }
      done();
    })));
  }
  /* after a stopped writer, its last frame first */
  const begin = Math.max(before ? 40 : 0, Math.min(DECODE_WAIT, Number(wait) > 0 ? Number(wait) : 0));
  return new Promise((done) => {
    let writer = null;
    let over = false;
    const timers = [];
    const end = (write) => {
      if (over) return;
      over = true;
      for (const timer of timers) clearTimeout(timer);
      try {
        if (writer) writer.pause();
      } catch (error) {
        /* it stops by itself */
      }
      if (!write) {
        done();
        return;
      }
      nextFrame(() => nextFrame(() => {
        if (mine()) {
          node.textContent = goal;
          DECODING.delete(node);
        }
        done();
      }));
    };
    turn.stop = () => end(false);
    timers.push(setTimeout(() => end(true), DECODE_STOP));
    timers.push(setTimeout(() => {
      node.textContent = scrambled(goal);  // its turn: glyphs of its own shape, which settle into it
      try {
        writer = library.create(node, { ...DECODE });
        Promise.resolve(writer.write(goal)).then(() => end(true), () => end(true));
      } catch (error) {
        end(true);
      }
    }, begin));
  });
}

/* -- the graph of my view (me.html) ------------------------------------------------------------------------------ */

/* the top of each card of a tree laid out down the page: nodes[i] is {parent}, the place of the node it hangs from
   (null at the top level), a parent always before its children; heights[i] is its card's height. A node with children
   sits at the middle of the span of its children; siblings are stacked in order with gap between their spans; a
   node's span is the larger of its own height and its children's total. Nodes at the top level are stacked as
   siblings are. Which column a node is in (its depth) is the caller's. */
function tidy(nodes, heights, gap) {
  const under = nodes.map(() => []);
  const level = [];
  nodes.forEach((node, at) => {
    const parent = node ? node.parent : null;
    (Number.isInteger(parent) && parent >= 0 && parent < at ? under[parent] : level).push(at);
  });
  const inner = nodes.map(() => 0);
  const span = nodes.map(() => 0);
  for (let at = nodes.length - 1; at >= 0; at -= 1) {  // children come after their parent: they are measured first
    inner[at] = under[at].reduce((sum, child) => sum + span[child], 0) + gap * Math.max(0, under[at].length - 1);
    span[at] = Math.max(heights[at], inner[at]);
  }
  const top = nodes.map(() => 0);
  const stack = (group, from) => {
    let at = from;
    for (const node of group) {
      top[node] = at + (span[node] - heights[node]) / 2;
      stack(under[node], at + (span[node] - inner[node]) / 2);
      at += span[node] + gap;
    }
  };
  stack(level, 0);
  return top;
}
