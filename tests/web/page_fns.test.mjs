// The shared script's functions, run by node over a small stand-in for the page (run from test_pages.py).
// page.js is a classic script with no exports: it is run in a context of its own and its functions are read off it;
// its top-level const bindings are not properties of the context, so they are read by running an expression in it.

import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const SOURCE = readFileSync(new URL("../../src/construction_games/web/page.js", import.meta.url), "utf8");

/* an element: what el() and the helpers use of one */
class Element {
  constructor(tag) {
    this.tagName = tag.toUpperCase();
    this.childNodes = [];
    this.attributes = {};
    this.className = "";
    this.own = "";
    this.tone = "";
    this.parentElement = null;
  }
  append(...children) {
    for (const child of children) this.insert(child, this.childNodes.length);
  }
  replaceChildren(...children) {
    for (const child of this.childNodes) if (child instanceof Element) child.parentElement = null;
    this.childNodes = [];
    this.own = "";
    this.append(...children);
  }
  insert(child, at) {
    const node = typeof child === "string" ? { textContent: child } : child;
    if (node instanceof Element) node.parentElement = this;
    this.childNodes.splice(at, 0, node);
  }
  setAttribute(name, value) { this.attributes[name] = String(value); }
  getAttribute(name) { return name in this.attributes ? this.attributes[name] : null; }
  get children() { return this.childNodes.filter((child) => child instanceof Element); }
  get textContent() { return this.own + this.childNodes.map((child) => child.textContent).join(""); }
  set textContent(value) { this.own = String(value); this.childNodes = []; }
  sibling(step) {
    const kin = this.parentElement ? this.parentElement.children : [];
    const at = kin.indexOf(this);
    return at < 0 ? null : kin[at + step] || null;
  }
  get previousElementSibling() { return this.sibling(-1); }
  get nextElementSibling() { return this.sibling(1); }
  /* a selector of the form tag.class (either part may be left out) */
  matches(selector) {
    const [tag, ...wanted] = selector.split(".");
    return (!tag || this.tagName === tag.toUpperCase()) && wanted.every((name) => classes(this).includes(name));
  }
}

const classes = (node) => node.className.split(" ").filter(Boolean);

/* page.js loaded in a page of its own: the libraries given (or absent), the motion preference, the document's state,
   the tab's storage (a property descriptor for window.sessionStorage; absent when none is given) */
function load({ rough, animate, reduce = false, ready = "complete", accent = "#2c6b5e", storage, ids = {} } = {}) {
  const listeners = {};
  const root = new Element("html");
  const document = {
    readyState: ready,
    documentElement: root,
    createElement: (tag) => new Element(tag),
    getElementById: (id) => (Object.hasOwn(ids, id) ? ids[id] : null),
    addEventListener: (name, listener) => { (listeners[name] = listeners[name] || []).push(listener); },
  };
  const shared = { "--accent": " " + accent, "--t-draw": " 700ms", "--t-arrive": " 200ms", "--ease": " ease-out" };
  const getComputedStyle = (node) => ({
    getPropertyValue: (name) => (name === "--tone" ? node.tone : shared[name] || ""),
  });
  const matchMedia = (query) => ({ media: query, matches: reduce && query === "(prefers-reduced-motion: reduce)" });
  const context = vm.createContext({
    document,
    getComputedStyle,
    matchMedia,
    location: { pathname: "/s/0123" },
    fetch: async () => { throw new Error("a test asks no server"); },
  });
  context.window = context;
  if (rough !== undefined) context.RoughNotation = rough;
  if (animate !== undefined) context.autoAnimate = animate;
  if (storage !== undefined) Object.defineProperty(context, "sessionStorage", storage);
  vm.runInContext(SOURCE, context);
  return {
    context,
    document,
    read: (expression) => vm.runInContext(expression, context),
    fire: (name) => { for (const listener of listeners[name] || []) listener(); },
  };
}

/* a Rough Notation stand-in that records what it was asked. Like the library, it puts its svg beside the node when
   the node is in a parent: just before it for a highlight, just after it for the other types; showing a mark empties
   and redraws that same svg. */
function recording() {
  const asked = [];
  return {
    asked,
    annotate(node, config) {
      let svg = null;
      if (node.parentElement) {
        svg = new Element("svg");
        svg.className = "rough-annotation";
        const kin = node.parentElement.childNodes;
        node.parentElement.insert(svg, kin.indexOf(node) + (config.type === "highlight" ? 0 : 1));
      }
      const made = {
        node, config, svg, shown: 0, removed: 0,
        show() { made.shown += 1; if (svg) svg.childNodes = [new Element("path")]; },
        remove() { made.removed += 1; },
      };
      asked.push(made);
      return made;
    },
  };
}

test("the seven kinds, in their order", () => {
  const { read } = load();
  assert.deepEqual([...read("KINDS")], ["meaning", "position", "reason", "objection", "example", "condition", "link"]);
});

test("a card holds its kind in words and the words in quotation marks, in its kind's class", () => {
  const { context } = load();
  const made = context.card({ state: "reason", words: "x" });
  assert.equal(made.tagName, "DIV");
  assert.ok(classes(made).includes("card") && classes(made).includes("kind-reason"));
  assert.ok(made.textContent.includes("Because"));
  assert.ok(made.textContent.includes("“x”"));
  assert.deepEqual(made.children.map((child) => child.className), ["state", "words"]);
});

test("a card on the group page names a kind for a group: only where a person stands is worded differently", () => {
  const { context, read } = load();
  const group = read("GROUP_WORDS");
  const mine = read("STATE_WORDS");
  assert.equal(group.position, "Where people stand");
  for (const kind of read("KINDS")) if (kind !== "position") assert.equal(group[kind], mine[kind]);
  const made = context.card({ state: "position", words: "x" }, group);
  assert.equal(made.textContent, "Where people stand“x”");
  assert.ok(classes(made).includes("kind-position"));
  assert.equal(context.card({ state: "position", words: "x" }).textContent, "Where you stand“x”");
});

// a statement's argument on its card (spec 2f). Every statement is invented.

/* the spec's example: "not" and "would" on the statement, a condition inside it with its own "could" */
const EXAMPLE = {
  state: "position",
  words: "I would not trust it if one company could change the rules",
  argument: {
    marks: [{ kind: "negation", word: "not" }, { kind: "modal", word: "would" }],
    relations: [{ kind: "condition", word: "if", words: "one company could change the rules",
      marks: [{ kind: "modal", word: "could" }], relations: [] }],
  },
};

/* the words of the tags directly under node */
const tagWords = (node) => node.children.filter((child) => classes(child).includes("tag")).map((tag) => tag.textContent);

/* every element under node, node first */
const everyElement = (node) => [node, ...node.children.flatMap(everyElement)];

/* the shape of a tree of elements: each one's tag, classes, attributes and text, its children's in order */
const shape = (node) => ({
  tag: node.tagName, className: node.className, attributes: { ...node.attributes }, text: node.textContent,
  children: node.children.map(shape),
});

test("a card of a statement with no mark and no relation is the card it was before, whatever argument it was sent", () => {
  const { context } = load();
  const before = shape(context.card({ state: "position", words: "it is too slow" }));
  for (const argument of [undefined, null, {}, { marks: [], relations: [] }, "not", { marks: "not", relations: 3 },
    { marks: [{ kind: "negation" }], relations: [{ kind: "reason", word: "because" }] }]) {
    const made = context.card({ state: "position", words: "it is too slow", argument });
    assert.deepEqual(shape(made), before, JSON.stringify(argument));
  }
  assert.deepEqual(before.children.map((child) => child.className), ["state", "words"]);
});

test("the spec's example: two tags on the statement, one relation line on condition, the clause's own tag", () => {
  const { context } = load();
  const made = context.card(EXAMPLE);
  assert.ok(classes(made).includes("card") && classes(made).includes("kind-position"));
  const [head, words, relations] = made.children;
  assert.equal(made.children.length, 3);
  // the tags stand beside the kind, at the top of the card
  assert.deepEqual(classes(head), ["head"]);
  const [state, tags] = head.children;
  assert.equal(state.className, "state");
  assert.equal(state.textContent, "Where you stand");
  assert.deepEqual(classes(tags), ["marks"]);
  assert.deepEqual(tagWords(tags).sort(), ["not", "would"]);
  assert.equal(words.className, "words");
  assert.equal(words.textContent, "“I would not trust it if one company could change the rules”");
  // under the words, one line per relation, in the kind's tone and words
  assert.deepEqual(classes(relations), ["relations"]);
  assert.equal(relations.children.length, 1);
  const [line] = relations.children;
  assert.ok(classes(line).includes("relation") && classes(line).includes("kind-condition") && classes(line).includes("d1"));
  assert.ok(line.textContent.includes("on condition that"));
  assert.ok(line.textContent.includes("“one company could change the rules”"));
  const [lead, clause, own] = line.children;
  assert.deepEqual([lead.className, clause.className, own.className], ["lead", "clause", "marks"]);
  assert.equal(lead.textContent, "on condition that");
  assert.deepEqual(tagWords(own), ["could"]);
  assert.equal(line.textContent, "on condition that “one company could change the rules” could");
});

test("nothing on an argued card holds a construction's name, a score or any number", () => {
  const { context } = load();
  const made = context.card(EXAMPLE);
  for (const node of everyElement(made)) {
    const said = [node.className, node.textContent, ...Object.entries(node.attributes).flat()].join(" ");
    assert.ok(!said.includes("cx."), said);
    assert.ok(!/\d/.test(said.replace(/\bd[1-3]\b/g, "")), said);  // a line's depth class alone (d1, d2, d3)
  }
});

test("a nested relation is a line one level further in, after the line of the clause it hangs under", () => {
  const { context } = load();
  const nested = { kind: "reason", word: "because", words: "nobody would check them", marks: [{ kind: "modal", word: "would" }],
    relations: [] };
  const row = { state: "position", words: "x", argument: { marks: [], relations: [
    { kind: "objection", word: "but", words: "the rules can change because nobody would check them", marks: [],
      relations: [nested] },
    { kind: "example", word: "for instance", words: "a fee doubled overnight", marks: [], relations: [] },
  ] } };
  const made = context.card(row);
  // no mark on the statement itself: no tags, the kind where it always is
  assert.deepEqual(made.children.map((child) => child.className), ["state", "words", "relations"]);
  const lines = made.children[2].children;
  assert.deepEqual(lines.map((line) => classes(line).find((name) => /^d\d$/.test(name))), ["d1", "d2", "d1"]);
  assert.deepEqual(lines.map((line) => classes(line).find((name) => name.startsWith("kind-"))),
    ["kind-objection", "kind-reason", "kind-example"]);
  assert.deepEqual(lines.map((line) => line.children[0].textContent), ["but", "because", "for example"]);
  assert.deepEqual(tagWords(lines[1].children[2]), ["would"]);
  assert.equal(lines[2].children.length, 2);  // a clause with no mark has no tags
});

test("a relation's lead words are its kind's own, never the person's connective", () => {
  const { context } = load();
  const lead = (kind, word) => {
    const made = context.card({ state: "position", words: "x", argument: { marks: [], relations: [
      { kind, word, words: "y", marks: [], relations: [] }] } });
    const [line] = made.children[made.children.length - 1].children;
    return [line.children[0].textContent, classes(line).filter((name) => name.startsWith("kind-"))];
  };
  assert.deepEqual(lead("reason", "since"), ["because", ["kind-reason"]]);
  assert.deepEqual(lead("condition", "unless"), ["on condition that", ["kind-condition"]]);
  assert.deepEqual(lead("objection", "although"), ["but", ["kind-objection"]]);
  assert.deepEqual(lead("example", "for instance"), ["for example", ["kind-example"]]);
  // a kind the page does not know: the person's connective, in no kind's tone
  assert.deepEqual(lead("aside", "by the way"), ["by the way", []]);
});

test("a negation's tag is not, whatever word it was read from; a modal's and a hedge's are the word as sent", () => {
  const { context } = load();
  const made = context.card({ state: "reason", words: "I think it won’t last", argument: { marks: [
    { kind: "negation", word: "n’t" }, { kind: "hedge", word: "I think" }, { kind: "modal", word: "Could" }],
  relations: [] } });
  const [head] = made.children;
  assert.deepEqual(tagWords(head.children[1]), ["not", "I think", "Could"]);
  assert.equal(made.children.length, 2);  // no relation: no lines
});

test("a person's words and a mark's word holding markup go in as text: no element is made of them", () => {
  const { context } = load();
  const markup = "<img src=x onerror=alert(1)>";
  const made = context.card({ state: "reason", words: markup + " and <b>bold</b>", argument: {
    marks: [{ kind: "hedge", word: "<b>maybe</b>" }],
    relations: [{ kind: "reason", word: "<i>as</i>", words: markup, marks: [{ kind: "modal", word: "<img src=y>" }],
      relations: [] }],
  } });
  const every = everyElement(made);
  // only the elements the card makes itself; none of an attribute or a property that would parse markup
  assert.deepEqual([...new Set(every.map((node) => node.tagName))].sort(), ["DIV", "SPAN"]);
  for (const node of every) {
    for (const parsed of ["innerHTML", "outerHTML"]) assert.ok(!Object.hasOwn(node, parsed), parsed);
    assert.deepEqual(Object.keys(node.attributes), []);
  }
  for (const text of ["“" + markup + " and <b>bold</b>”", "<b>maybe</b>", "“" + markup + "”", "<img src=y>"]) {
    assert.ok(made.textContent.includes(text), text);
  }
});

test("a highlight is one pass of the pen, the other marks two", () => {
  const rough = recording();
  const { context } = load({ rough });
  const parent = new Element("p");
  const node = new Element("span");
  parent.append(node);
  context.mark(node, "highlight");
  context.mark(node, "underline");
  assert.equal(rough.asked[0].config.iterations, 1);
  assert.equal(rough.asked[1].config.iterations, 2);
});

test("how a record was read lists its constructions, then the argument rows only when there are any", () => {
  const { context } = load();
  const terms = (list) => list.children.map((child) => [child.tagName, child.textContent]);
  const plain = context.readAs({ constructions: ["cx-f1", "cx-f2"], contributions: 3 }, "g-hash");
  assert.equal(plain.tagName, "DL");
  assert.deepEqual(terms(plain), [
    ["DT", "Constructions"], ["DD", "cx-f1 cx-f2"],
    ["DT", "Contributions"], ["DD", "3"],
    ["DT", "Grammar"], ["DD", "g-hash"],
  ]);
  const none = context.readAs({ constructions: ["cx-f1"], argument_constructions: [], contributions: 1 }, "g-hash");
  assert.deepEqual(terms(none).map(([, text]) => text), ["Constructions", "cx-f1", "Contributions", "1", "Grammar", "g-hash"]);
  const argued = context.readAs({ constructions: ["cx-f1"], argument_constructions: ["cx-a1", "cx-a2"], contributions: 1 }, "g-hash");
  assert.deepEqual(terms(argued), [
    ["DT", "Constructions"], ["DD", "cx-f1"],
    ["DT", "Argument"], ["DD", "cx-a1 cx-a2"],
    ["DT", "Contributions"], ["DD", "1"],
    ["DT", "Grammar"], ["DD", "g-hash"],
  ]);
});

test("a card does not show what it was read from nor the sentiment", () => {
  const { context } = load();
  const made = context.card({ state: "meaning", words: "a shared ledger", said: "the turn", sentiment: "positive" });
  assert.equal(made.textContent, "What it means“a shared ledger”");
});

test("a card of a kind it does not know shows the kind as written, with no kind class; one with none shows no kind", () => {
  const { context } = load();
  const unknown = context.card({ state: "aside", words: "x" });
  assert.deepEqual(classes(unknown), ["card"]);
  assert.equal(unknown.textContent, "aside“x”");
  const none = context.card({ words: "x" });
  assert.deepEqual(classes(none), ["card"]);
  assert.equal(none.textContent, "“x”");
  assert.ok(!none.textContent.includes("undefined"));
});

test("a quotation holds its words in a span inside its blockquote, then the work and the passage", () => {
  // a highlight is drawn over each of its node's boxes: a block has one, to the column's edge; the span has one per
  // line, which ends with the words
  const { context } = load();
  const made = context.quotation("Words a work holds.", "An invented work", "§ 2");
  assert.equal(made.tagName, "FIGURE");
  assert.deepEqual(classes(made), ["quotation"]);
  const [quote, caption] = made.children;
  assert.equal(quote.tagName, "BLOCKQUOTE");
  assert.equal(quote.childNodes.length, 1);
  const [words] = quote.children;
  assert.equal(words.tagName, "SPAN");
  assert.deepEqual(classes(words), ["quoted"]);
  assert.equal(words.textContent, "Words a work holds.");
  assert.equal(quote.textContent, "Words a work holds.");
  assert.equal(caption.tagName, "FIGCAPTION");
  assert.equal(caption.textContent, "An invented work, § 2");
});

test("the question a place of the group's map puts in the box: one per kind, its topic filled in", () => {
  const { context } = load();
  const asked = {};
  for (const state of ["meaning", "position", "reason", "objection", "example", "condition", "link"]) {
    asked[state] = context.questionFor(state, "ethereum");
  }
  assert.deepEqual(asked, {
    meaning: "What does ethereum mean to the group?",
    position: "Where do people stand on ethereum?",
    reason: "What reasons do people give for where they stand on ethereum?",
    objection: "What do people say against ethereum?",
    example: "What examples do people give about ethereum?",
    condition: "Under what conditions do people accept ethereum?",
    link: "What do people link ethereum to?",
  });
  assert.equal(context.questionFor("meaning", "decentralization"), "What does decentralization mean to the group?");
  assert.equal(context.questionFor("aside", "ethereum"), "");  // a kind it does not know asks nothing
});

test("a mark does nothing and throws nothing when the library is absent", () => {
  const { context } = load();
  const drawn = context.mark(new Element("span"), "highlight");
  assert.equal(typeof drawn.show, "function");
  assert.equal(typeof drawn.remove, "function");
  drawn.show();
  drawn.remove();
});

test("a mark does nothing and throws nothing when the library throws", () => {
  const throwing = { annotate() { throw new Error("no"); } };
  const { context } = load({ rough: throwing });
  const drawn = context.mark(new Element("span"), "highlight");
  assert.equal(typeof drawn.show, "function");
  assert.equal(typeof drawn.remove, "function");
  drawn.show();
  drawn.remove();
  const failing = { annotate: () => ({ show() { throw new Error("no"); }, remove() { throw new Error("no"); } }) };
  const later = load({ rough: failing }).context.mark(new Element("span"), "box");
  later.show();
  later.remove();
});

test("a mark draws in the node's tone, with one stroke width and one drawing time", () => {
  const rough = recording();
  const { context } = load({ rough });
  const node = new Element("div");
  node.tone = " #397c43";
  const drawn = context.mark(node, "underline");
  const [made] = rough.asked;
  assert.equal(made.node, node);
  assert.equal(made.config.type, "underline");
  assert.equal(made.config.color, "#397c43");
  assert.equal(made.config.strokeWidth, 2);
  assert.equal(made.config.animationDuration, 700);
  assert.equal(made.config.animate, true);
  drawn.show();
  drawn.remove();
  assert.deepEqual([made.shown, made.removed], [1, 1]);
});

test("a mark on a node with no tone is in the accent", () => {
  const rough = recording();
  load({ rough, accent: "#7fc2b0" }).context.mark(new Element("span"), "bracket");
  assert.equal(rough.asked[0].config.color, "#7fc2b0");
  assert.equal(rough.asked[0].config.type, "bracket");
});

test("each style of mark is one of the library's types; a style it does not know draws nothing", () => {
  const rough = recording();
  const { context } = load({ rough });
  for (const style of ["highlight", "underline", "box", "crossed", "bracket"]) context.mark(new Element("span"), style);
  assert.deepEqual(rough.asked.map((made) => made.config.type), ["highlight", "underline", "box", "crossed-off", "bracket"]);
  const drawn = context.mark(new Element("span"), "circle");
  assert.equal(rough.asked.length, 5);
  drawn.show();
});

test("a mark is hidden from screen readers, on whichever side of its node the library puts it", () => {
  const rough = recording();
  const { context } = load({ rough });
  for (const style of ["highlight", "underline", "box", "crossed", "bracket"]) {
    const parent = new Element("p");
    const before = new Element("span");
    const node = new Element("span");
    const after = new Element("span");
    parent.append(before, node, after);
    context.mark(node, style);
    const made = rough.asked[rough.asked.length - 1];
    assert.ok(made.svg, style);
    assert.equal(made.svg.getAttribute("aria-hidden"), "true", style);
    assert.equal(before.getAttribute("aria-hidden"), null, style);  // its neighbours are left as they are
    assert.equal(after.getAttribute("aria-hidden"), null, style);
  }
});

test("a mark shown again stays hidden from screen readers", () => {
  const rough = recording();
  const { context } = load({ rough });
  const parent = new Element("p");
  const node = new Element("span");
  parent.append(node);
  const drawn = context.mark(node, "highlight");
  drawn.show();
  drawn.show();  // a second show redraws the mark in its same svg
  assert.equal(rough.asked[0].shown, 2);
  assert.equal(rough.asked[0].svg.getAttribute("aria-hidden"), "true");
});

test("a mark on a node with no parent (the library makes no svg) throws nothing", () => {
  const rough = recording();
  const drawn = load({ rough }).context.mark(new Element("span"), "bracket");
  assert.equal(rough.asked[0].svg, null);
  drawn.show();
  drawn.remove();
});

test("a highlight is the tone faded, so that the words stay readable", () => {
  const rough = recording();
  const { context, read } = load({ rough });
  const node = new Element("span");
  node.tone = "#397c43";
  context.mark(node, "highlight");
  const alpha = read("HIGHLIGHT_ALPHA");
  assert.ok(alpha > 0 && alpha < 0.5);
  assert.equal(rough.asked[0].config.color, "rgba(57, 124, 67, " + alpha + ")");
});

test("a colour is faded whatever way it is written", () => {
  const { context } = load();
  assert.equal(context.faded("#397c43", 0.25), "rgba(57, 124, 67, 0.25)");
  assert.equal(context.faded(" #abc ", 0.25), "rgba(170, 187, 204, 0.25)");
  assert.equal(context.faded("rgb(1, 2, 3)", 0.25), "rgba(1, 2, 3, 0.25)");
  assert.equal(context.faded("rgb(1 2 3)", 0.25), "rgba(1, 2, 3, 0.25)");
  assert.equal(context.faded("teal", 0.25), "color-mix(in srgb, teal 25%, transparent)");
});

test("a time is read with its unit", () => {
  const { context } = load();
  assert.equal(context.millis(" 700ms"), 700);
  assert.equal(context.millis(".2s"), 200);
  assert.ok(Number.isNaN(context.millis("")));
});

test("under reduced motion a mark is drawn already, and nothing arrives", () => {
  const rough = recording();
  const moved = [];
  const { context } = load({ rough, reduce: true, animate: (parent) => moved.push(parent) });
  assert.equal(context.reducedMotion(), true);
  context.mark(new Element("span"), "box");
  assert.equal(rough.asked[0].config.animate, false);
  context.arrive(new Element("ol"));
  assert.deepEqual(moved, []);
});

test("arriving does nothing and throws nothing when the library is absent or throws", () => {
  load().context.arrive(new Element("ol"));
  load({ animate: () => { throw new Error("no"); } }).context.arrive(new Element("ol"));
});

test("a parent settles over the arriving time, once however often it is asked", () => {
  const moved = [];
  const { context } = load({ animate: (parent, config) => moved.push([parent, config]) });
  const thread = new Element("ol");
  context.arrive(thread);
  context.arrive(thread);
  assert.equal(moved.length, 1);
  assert.equal(moved[0][0], thread);
  assert.equal(moved[0][1].duration, 200);
  assert.equal(moved[0][1].easing, "ease-out");
});

test("a parent asked for before the library has run is settled once it has", () => {
  const moved = [];
  const page = load({ ready: "loading" });
  const thread = new Element("ol");
  page.context.arrive(thread);  // the page's classic script runs before the module script
  assert.deepEqual(moved, []);
  page.context.autoAnimate = (parent) => moved.push(parent);  // the module script has run
  page.document.readyState = "interactive";
  page.fire("DOMContentLoaded");
  assert.deepEqual(moved, [thread]);
  page.context.arrive(thread);
  assert.deepEqual(moved, [thread]);
});

test("a parent asked for before a library that never came is simply still", () => {
  const page = load({ ready: "loading" });
  page.context.arrive(new Element("ol"));
  page.fire("DOMContentLoaded");
  page.context.arrive(new Element("ol"));
});

test("waiting is three dots with its words for screen readers", () => {
  const { context } = load();
  const shown = context.waiting("The interviewer is thinking");
  assert.ok(classes(shown).includes("wait"));
  assert.equal(shown.textContent, "The interviewer is thinking");
  const [words, ...dots] = shown.children;
  assert.equal(words.className, "sr");
  assert.equal(dots.length, 3);
  assert.ok(dots.every((dot) => dot.getAttribute("aria-hidden") === "true"));
});

test("reduced motion is read from the media query", () => {
  assert.equal(load().context.reducedMotion(), false);
  assert.equal(load({ reduce: true }).context.reducedMotion(), true);
});

// tidy, the layout of a view's graph. Its result is made an array of this realm, so that deepEqual compares the
// values and not the prototypes of two realms.
const tidy = (nodes, heights, gap) => [...load().context.tidy(nodes, heights, gap)];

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

test("nodes at the top level are stacked in order", () => {
  assert.deepEqual(tidy([{ parent: null }, { parent: null }], [20, 30], 10), [0, 30]);
});

test("a child listed after a later sibling of its parent still sits by its parent", () => {
  // a parent always comes before its children, not always right before them
  const top = tidy([{ parent: null }, { parent: 0 }, { parent: 0 }, { parent: 1 }], [20, 20, 20, 60], 10);
  assert.deepEqual(top, [35, 20, 70, 0]);
});

// the bar at the top of every page (page.js: header) and the token a tab remembers for it

/* the links of a bar, in order */
const barLinks = (nav) => everyElement(nav).filter((node) => node.tagName === "A");
/* what a screen reader reads of node: its text, without what is hidden from it */
const heard = (node) => (node.getAttribute("aria-hidden") === "true" ? ""
  : node.own + node.childNodes.map((child) => (child instanceof Element ? heard(child) : child.textContent)).join(""));
const where = (nav) => barLinks(nav).map((link) => [heard(link), link.getAttribute("href")]);
const TOKEN = "0123456789abcdef0123456789abcdef";

test("the bar is a nav named Pages: the study's name, the pages, then a slot at its right for the analysis line", () => {
  const { context } = load();
  const nav = context.header("group", "");
  assert.equal(nav.tagName, "NAV");
  assert.equal(nav.getAttribute("aria-label"), "Pages");
  const [name, list, slot] = nav.children;
  assert.equal(nav.children.length, 3);
  assert.equal(heard(name), "interview study");
  assert.equal(list.tagName, "UL");
  assert.ok(list.children.every((item) => item.tagName === "LI" && item.children.length === 1));
  assert.deepEqual(where(nav), [["The group", "/ask"]]);
  assert.equal(slot.getAttribute("id"), "analysed-line");
  assert.equal(slot.textContent, "");
});

test("the bar's prompt and the brackets round the current page are spans hidden from screen readers", () => {
  const nav = load().context.header("mine", TOKEN);
  const [name] = nav.children;
  const [prompt] = name.children;
  assert.equal(prompt.tagName, "SPAN");
  assert.equal(prompt.textContent.trim(), ">");
  assert.equal(prompt.getAttribute("aria-hidden"), "true");
  assert.equal(name.textContent, "> interview study");
  const [current] = barLinks(nav).filter((link) => link.getAttribute("aria-current") === "page");
  assert.equal(current.textContent, "[Your view]");
  const brackets = current.children;
  assert.deepEqual(brackets.map((one) => [one.tagName, one.textContent, one.getAttribute("aria-hidden")]),
    [["SPAN", "[", "true"], ["SPAN", "]", "true"]]);
  for (const other of barLinks(nav).filter((link) => link !== current)) assert.deepEqual(other.children, []);
});

test("the bar fills the page's own bar element when it is there, and fills it again in place", () => {
  const held = new Element("nav");
  const { context } = load({ ids: { pages: held } });
  const nav = context.header("interview", TOKEN, { group: false });
  assert.equal(nav, held);
  assert.equal(nav.className, "bar");
  assert.equal(nav.getAttribute("aria-label"), "Pages");
  assert.deepEqual(where(nav).map(([text]) => text), ["Your view", "Interview"]);
  assert.equal(context.header("interview", TOKEN), held);
  assert.equal(held.children.length, 3);
  assert.deepEqual(where(held).map(([text]) => text), ["The group", "Your view", "Interview"]);
});

test("the group's page is in the bar unless the page asks for it not to be", () => {
  const { context } = load();
  const texts = (nav) => where(nav).map(([text]) => text);
  assert.deepEqual(texts(context.header("interview", TOKEN)), ["The group", "Your view", "Interview"]);
  assert.deepEqual(texts(context.header("interview", TOKEN, { group: true })), ["The group", "Your view", "Interview"]);
  assert.deepEqual(texts(context.header("interview", TOKEN, {})), ["The group", "Your view", "Interview"]);
  assert.deepEqual(texts(context.header("interview", TOKEN, { group: false })), ["Your view", "Interview"]);
});

test("the bar marks the page it is on as the current one, and no other", () => {
  for (const [here, current] of [["group", "The group"], ["mine", "Your view"], ["interview", "Interview"]]) {
    const nav = load().context.header(here, TOKEN);
    const marked = barLinks(nav).filter((link) => link.getAttribute("aria-current") !== null);
    assert.deepEqual(marked.map((link) => [heard(link), link.getAttribute("aria-current")]), [[current, "page"]], here);
  }
  const elsewhere = load().context.header("aside", TOKEN);
  assert.ok(barLinks(elsewhere).every((link) => link.getAttribute("aria-current") === null));
});

test("a person's own two pages are in the bar only with their token", () => {
  const { context } = load();
  assert.deepEqual(where(context.header("mine", TOKEN)), [
    ["The group", "/ask"], ["Your view", "/me/" + TOKEN], ["Interview", "/s/" + TOKEN]]);
  for (const none of ["", undefined, null, 7, {}, ["x"]]) {
    assert.deepEqual(where(context.header("group", none)), [["The group", "/ask"]], String(none));
  }
});

test("a token holding markup makes no element in the bar: its links are built by text and attribute", () => {
  const { context } = load();
  const token = '"><script>alert(1)</script><img src=x onerror=alert(2)>';
  const nav = context.header("interview", token);
  const every = everyElement(nav);
  assert.deepEqual([...new Set(every.map((node) => node.tagName))].sort(), ["A", "LI", "NAV", "P", "SPAN", "UL"]);
  for (const node of every) {
    for (const parsed of ["innerHTML", "outerHTML"]) assert.ok(!Object.hasOwn(node, parsed), parsed);
  }
  assert.deepEqual(barLinks(nav).map(heard), ["The group", "Your view", "Interview"]);
  assert.ok(!nav.textContent.includes("script") && !nav.textContent.includes("<"));
  // the token is one part of each path, escaped: it cannot end the attribute or reach another path
  assert.deepEqual(barLinks(nav).slice(1).map((link) => link.getAttribute("href")),
    ["/me/" + encodeURIComponent(token), "/s/" + encodeURIComponent(token)]);
});

/* a tab's storage as sessionStorage is: a key's value as text, or null */
function tabStorage() {
  const held = new Map();
  return { held, getItem: (key) => (held.has(key) ? held.get(key) : null), setItem: (key, value) => { held.set(key, String(value)); } };
}

test("a tab remembers a person's token under cg-token, and remembers none to begin with", () => {
  const store = tabStorage();
  const { context } = load({ storage: { value: store } });
  assert.equal(context.remembered(), "");
  context.remember(TOKEN);
  assert.deepEqual([...store.held], [["cg-token", TOKEN]]);
  assert.equal(context.remembered(), TOKEN);
});

/* values that are not a token's shape (32 lowercase hex characters) */
const NOT_TOKENS = ["..", "\uD800", "/x", TOKEN.toUpperCase(), TOKEN.slice(1), TOKEN + "0", "g".repeat(32),
  " " + TOKEN.slice(1), "x?y=1", "//evil.example"];

test("no token, or none that is text, is remembered over the one a tab holds", () => {
  const store = tabStorage();
  const { context } = load({ storage: { value: store } });
  context.remember(TOKEN);
  for (const none of ["", undefined, null, 7]) context.remember(none);
  assert.equal(context.remembered(), TOKEN);
});

test("a tab remembers nothing that is not a token's shape", () => {
  const store = tabStorage();
  const { context } = load({ storage: { value: store } });
  for (const value of NOT_TOKENS) context.remember(value);
  assert.deepEqual([...store.held], []);
  context.remember(TOKEN);
  for (const value of NOT_TOKENS) context.remember(value);
  assert.deepEqual([...store.held], [["cg-token", TOKEN]]);
});

test("a remembered value that is not a token's shape is ignored", () => {
  for (const value of NOT_TOKENS) {
    const store = tabStorage();
    store.held.set("cg-token", value);
    const { context } = load({ storage: { value: store } });
    assert.equal(context.remembered(), "", JSON.stringify(value));
    assert.deepEqual(where(context.header("group", context.remembered())), [["The group", "/ask"]]);
  }
});

test("with storage unavailable a tab remembers nothing, and nothing throws", () => {
  const unavailable = [
    {},  // no storage at all
    { storage: { get() { throw new Error("SecurityError: storage is disabled"); } } },  // blocked: reading it throws
    { storage: { value: { getItem() { throw new Error("no"); }, setItem() { throw new Error("QuotaExceededError"); } } } },
    { storage: { value: null } },
  ];
  for (const given of unavailable) {
    const { context } = load(given);
    context.remember(TOKEN);
    assert.equal(context.remembered(), "");
  }
});
