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
   only with their token (a non-empty string), the group's unless options.group is false (an interview that is still
   open), then the slot at its right for the line of the analysis (#analysed-line, empty until a page fills it). It
   fills the page's own bar element (#pages) when the page holds one, so nothing moves, and returns it; else it makes
   one. Built by text and attribute alone: a token is one part of a path, escaped, and never markup. */
function header(here, token, options) {
  const group = !(options && options.group === false);
  const known = typeof token === "string" && token !== "";
  const items = BAR_PAGES.filter((page) => (page.here === "group" ? group : known)).map((page) => {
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

/* -- the look: one card, one mark, one way of arriving, one way of waiting (their styles are in page.css) -------- */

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

/* the one way of waiting: three quiet dots where what is awaited will appear, its words for screen readers */
function waiting(text) {
  const dot = () => el("span", { className: "dot", attrs: { "aria-hidden": "true" } });
  return el("span", { className: "wait" }, el("span", { className: "sr", text }), dot(), dot(), dot());
}

/* -- the map of what the group covered (ask.html) ---------------------------------------------------------------- */

/* the question a place of the map puts in the question box, one per kind, its topic filled in */
const QUESTIONS = {
  meaning: "What does {topic} mean to the group?",
  position: "Where do people stand on {topic}?",
  reason: "What reasons do people give for where they stand on {topic}?",
  objection: "What do people say against {topic}?",
  example: "What examples do people give about {topic}?",
  condition: "Under what conditions do people accept {topic}?",
  link: "What do people link {topic} to?",
};

/* the question about the place of state and topic; "" for a kind it does not know */
function questionFor(state, topic) {
  return Object.hasOwn(QUESTIONS, state) ? QUESTIONS[state].split("{topic}").join(topic) : "";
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
