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

/* a clock the page's timers run on: nothing runs until the test moves it on (tick), and then in the order due */
function clock() {
  let now = 0;
  let made = 0;
  const due = [];
  const add = (run, after, every) => {
    made += 1;
    due.push({ id: made, at: now + Math.max(0, Number(after) || 0), run, every });
    return made;
  };
  const clear = (id) => {
    const at = due.findIndex((one) => one.id === id);
    if (at >= 0) due.splice(at, 1);
  };
  return {
    get now() { return now; },
    due,
    setTimeout: (run, after) => add(run, after, 0),
    setInterval: (run, every) => add(run, every, Math.max(1, Number(every) || 1)),
    clearTimeout: clear,
    clearInterval: clear,
    /* the clock moved on by ms: every timer due by then runs, in order, and what it settles settles */
    async tick(ms) {
      const until = now + ms;
      for (;;) {
        await new Promise((next) => setImmediate(next));
        due.sort((one, other) => one.at - other.at || one.id - other.id);
        const next = due[0];
        if (!next || next.at > until) break;
        now = next.at;
        if (next.every) next.at += next.every;
        else due.shift();
        next.run();
      }
      now = until;
      await new Promise((next) => setImmediate(next));
    },
  };
}

/* page.js loaded in a page of its own: the libraries given (or absent), the motion preference, the document's state,
   the tab's storage (a property descriptor for window.sessionStorage; absent when none is given), the elements the
   document holds by id, and the clock its timers run on */
function load({ rough, animate, glitch, reduce = false, ready = "complete", accent = "#2c6b5e", storage, ids = {},
  time = clock() } = {}) {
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
    setTimeout: time.setTimeout,
    clearTimeout: time.clearTimeout,
    setInterval: time.setInterval,
    clearInterval: time.clearInterval,
  });
  context.window = context;
  if (rough !== undefined) context.RoughNotation = rough;
  if (animate !== undefined) context.autoAnimate = animate;
  if (glitch !== undefined) context.GlitchedWriter = glitch;
  if (storage !== undefined) Object.defineProperty(context, "sessionStorage", storage);
  vm.runInContext(SOURCE, context);
  return {
    context,
    document,
    time,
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
  const nav = context.header("interview", TOKEN, { alone: true });
  assert.equal(nav, held);
  assert.equal(nav.className, "bar");
  assert.equal(nav.getAttribute("aria-label"), "Pages");
  assert.deepEqual(where(nav).map(([text]) => text), ["Interview"]);
  assert.equal(context.header("interview", TOKEN), held);
  assert.equal(held.children.length, 3);
  assert.deepEqual(where(held).map(([text]) => text), ["The group", "Your view", "Interview"]);
});

test("a page that asks to stand alone (an interview still open) offers no other page, itself marked current", () => {
  const { context } = load();
  const texts = (nav) => where(nav).map(([text]) => text);
  for (const options of [undefined, {}, { alone: false }]) {
    assert.deepEqual(texts(context.header("interview", TOKEN, options)), ["The group", "Your view", "Interview"]);
  }
  const alone = context.header("interview", TOKEN, { alone: true });
  assert.deepEqual(where(alone), [["Interview", "/s/" + TOKEN]]);
  assert.deepEqual(barLinks(alone).map((link) => link.getAttribute("aria-current")), ["page"]);
  // the other links come back with the option gone (the interview has ended)
  assert.deepEqual(texts(context.header("interview", TOKEN)), ["The group", "Your view", "Interview"]);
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

// the group's graph (page.js: forest, marks, lit), drawn from what /api/graph sends. Every label is invented.

const TOPICS = ["decentralization", "ethereum", "cosmolocalism"];
/* a node of a made-up graph, as the server sends one */
const idea = (id, topic, kind, label, holders, said = []) => ({ id, topic, kind, label, holders, said });
/* a made-up graph: the server's keys, with what a test gives */
const graphOf = ({ nodes = [], edges = [], other = [], spoke = {} } = {}) => ({
  topics: TOPICS, states: ["meaning", "position", "reason", "objection", "example", "condition", "link"],
  nodes, edges, other, spoke: { decentralization: 3, ethereum: 2, cosmolocalism: 1, ...spoke }, thick: 2,
});
/* forest's nodes as plain data of this realm */
const forestOf = (graph) => JSON.parse(JSON.stringify(load().context.forest(graph)));
/* each drawn node's id, the id of the node it is drawn under (null for a topic) and its depth */
const drawnAs = (drawn) => drawn.map((one) => [one.id, one.parent === null ? null : drawn[one.parent].id, one.depth]);

const LEDGER = idea("n-m1", "decentralization", "meaning", "a shared ledger", 2);
const LOCAL = idea("n-p1", "decentralization", "position", "keep data local", 3);
const NOBODY = idea("n-p2", "decentralization", "position", "trust no one", 2);
const DECIDE = idea("n-r1", "decentralization", "reason", "communities decide", 2,
  [{ state: "reason", words: "the people there decide", sentiment: "in favour" }]);

test("a child under two parents is drawn once, under the parent most people hold it under, the other in also", () => {
  const drawn = forestOf(graphOf({
    nodes: [LEDGER, LOCAL, NOBODY, DECIDE],
    edges: [{ parent: "n-p2", child: "n-r1", holders: 1 }, { parent: "n-p1", child: "n-r1", holders: 2 }],
  }));
  assert.deepEqual(drawnAs(drawn), [
    ["topic:decentralization", null, 0],
    ["n-m1", "topic:decentralization", 1],
    ["n-p1", "topic:decentralization", 1],
    ["n-r1", "n-p1", 2],
    ["n-p2", "topic:decentralization", 1],
  ]);
  const decide = drawn.find((one) => one.id === "n-r1");
  assert.deepEqual(decide.also, ["n-p2"]);
  assert.deepEqual([decide.kind, decide.label, decide.holders, decide.of, decide.other], ["reason", "communities decide", 2, 3, false]);
  assert.deepEqual(decide.said, DECIDE.said);
  assert.deepEqual(drawn.filter((one) => one.id !== "n-r1").map((one) => one.also), [[], [], [], []]);
  const [topic] = drawn;
  assert.deepEqual([topic.kind, topic.label, topic.holders, topic.of, topic.other, topic.said], ["topic", "decentralization", 3, 3, false, []]);
});

test("when two parents hold a child for as many people, the one first in the graph's nodes wins, never the edges' order", () => {
  // the server sorts edges by their hashed ids: here the edges name n-p2 first, the nodes (topic, kind, label) n-p1
  const drawn = forestOf(graphOf({
    nodes: [LOCAL, NOBODY, DECIDE],
    edges: [{ parent: "n-p2", child: "n-r1", holders: 2 }, { parent: "n-p1", child: "n-r1", holders: 2 }],
  }));
  assert.deepEqual(drawnAs(drawn).slice(1), [
    ["n-p1", "topic:decentralization", 1], ["n-r1", "n-p1", 2], ["n-p2", "topic:decentralization", 1]]);
  assert.deepEqual(drawn[2].also, ["n-p2"]);
  // and the other parents in the nodes' order too
  const third = idea("n-p3", "decentralization", "position", "a third view", 1);
  const more = forestOf(graphOf({
    nodes: [LOCAL, NOBODY, third, DECIDE],
    edges: [{ parent: "n-p3", child: "n-r1", holders: 1 }, { parent: "n-p2", child: "n-r1", holders: 1 },
      { parent: "n-p1", child: "n-r1", holders: 2 }],
  }));
  assert.deepEqual(more.find((one) => one.id === "n-r1").also, ["n-p2", "n-p3"]);
});

test("a child no edge names is drawn at its topic's own level; depth follows the data", () => {
  const drawn = forestOf(graphOf({
    nodes: [LEDGER, LOCAL, DECIDE, idea("n-o1", "decentralization", "objection", "a new elite", 1)],
    edges: [{ parent: "n-m1", child: "n-p1", holders: 2 }, { parent: "n-p1", child: "n-o1", holders: 1 }],
  }));
  assert.deepEqual(drawnAs(drawn), [
    ["topic:decentralization", null, 0],
    ["n-m1", "topic:decentralization", 1],
    ["n-p1", "n-m1", 2],
    ["n-o1", "n-p1", 3],
    ["n-r1", "topic:decentralization", 1],
  ]);
});

test("a parent always comes before its children, which keep the graph's order; the same graph draws the same", () => {
  const nodes = [LEDGER, LOCAL, NOBODY, DECIDE, idea("n-r2", "decentralization", "reason", "it is cheaper", 1),
    idea("n-x1", "decentralization", "example", "a village grid", 1)];
  const edges = [{ parent: "n-p1", child: "n-x1", holders: 1 }, { parent: "n-p1", child: "n-r2", holders: 1 },
    { parent: "n-p1", child: "n-r1", holders: 2 }];
  const drawn = forestOf(graphOf({ nodes, edges }));
  drawn.forEach((one, at) => { if (one.parent !== null) assert.ok(one.parent < at, one.id); });
  assert.deepEqual(drawn.filter((one) => one.parent === 2).map((one) => one.id), ["n-r1", "n-r2", "n-x1"]);
  assert.deepEqual(forestOf(graphOf({ nodes, edges })), drawn);
});

test("a topic with only uncategorised statements is drawn, with its other things said as a muted node", () => {
  const said = [{ state: "reason", words: "it just feels off", sentiment: null }, { state: "reason", words: "hard to say" }];
  const drawn = forestOf(graphOf({
    nodes: [LOCAL],
    other: [{ id: "n-e0", topic: "ethereum", kind: "reason", count: 2, said }],
  }));
  assert.deepEqual(drawnAs(drawn), [
    ["topic:decentralization", null, 0],
    ["n-p1", "topic:decentralization", 1],
    ["topic:ethereum", null, 0],
    ["n-e0", "topic:ethereum", 1],
  ]);
  const other = drawn[3];
  assert.deepEqual([other.kind, other.label, other.holders, other.of, other.other, other.also],
    ["reason", "", 2, 2, true, []]);
  assert.deepEqual(other.said, said);
  assert.equal(drawn[2].of, 2);
});

test("one person: a node held by one of one", () => {
  const drawn = forestOf(graphOf({ nodes: [idea("n-c1", "cosmolocalism", "position", "make it here", 1)] }));
  assert.deepEqual(drawnAs(drawn), [["topic:cosmolocalism", null, 0], ["n-c1", "topic:cosmolocalism", 1]]);
  assert.deepEqual([drawn[1].holders, drawn[1].of], [1, 1]);
  assert.equal(load().context.marks(drawn[1].holders, drawn[1].of), "●");
});

test("no node at all: nothing is drawn, not even a topic", () => {
  assert.deepEqual(forestOf(graphOf()), []);
  for (const given of [null, undefined, {}, { nodes: "x", edges: 3 }, { topics: TOPICS, nodes: [null, 7, "n-1"] }]) {
    assert.deepEqual(forestOf(given), [], JSON.stringify(given));
  }
});

test("a ring of parents loses no node and draws each once; a node is never its own parent", () => {
  const a = idea("n-a", "decentralization", "position", "a", 2);
  const b = idea("n-b", "decentralization", "reason", "b", 2);
  const c = idea("n-c", "decentralization", "example", "c", 1);
  const drawn = forestOf(graphOf({
    nodes: [c, a, b],
    edges: [{ parent: "n-a", child: "n-b", holders: 2 }, { parent: "n-b", child: "n-a", holders: 1 },
      { parent: "n-a", child: "n-c", holders: 1 }, { parent: "n-c", child: "n-c", holders: 5 }],
  }));
  assert.deepEqual(drawnAs(drawn), [
    ["topic:decentralization", null, 0],
    ["n-a", "topic:decentralization", 1],
    ["n-c", "n-a", 2],
    ["n-b", "n-a", 2],
  ]);
  assert.deepEqual(drawn[1].also, ["n-b"]);
  assert.deepEqual(drawn[2].also, []);
});

test("an edge naming a node the graph does not hold, or joining two topics, is no edge", () => {
  const there = idea("n-e1", "ethereum", "position", "too slow", 1);
  const drawn = forestOf(graphOf({
    nodes: [LOCAL, there],
    edges: [{ parent: "n-p1", child: "n-e1", holders: 3 }, { parent: "n-zz", child: "n-p1", holders: 3 }],
  }));
  assert.deepEqual(drawnAs(drawn), [
    ["topic:decentralization", null, 0], ["n-p1", "topic:decentralization", 1],
    ["topic:ethereum", null, 0], ["n-e1", "topic:ethereum", 1]]);
  assert.ok(drawn.every((one) => one.also.length === 0));
});

test("marks: one filled mark per person who holds it, one empty per other person who spoke; at most twelve", () => {
  const { context } = load();
  assert.equal(context.marks(2, 3), "●●○");
  assert.equal(context.marks(0, 3), "○○○");
  assert.equal(context.marks(3, 3), "●●●");
  assert.equal(context.marks(5, 3), "●●●");
  assert.equal(context.marks(2, 12), "●●" + "○".repeat(10));
  assert.equal(context.marks(2, 13), "");  // the number alone carries it
  for (const [held, of] of [[1, 0], [1, -2], [1, 2.5], ["2", "3"], [null, undefined]]) {
    assert.equal(context.marks(held, of), "", JSON.stringify([held, of]));
  }
  assert.equal(context.marks(-1, 2), "○○");
});

test("lit: the ids an answer's nodes lists name, once each", () => {
  const { context } = load();
  const of = (nodes) => [...context.lit(nodes)].sort();
  assert.deepEqual(of([["n-a", "n-b"], ["n-b"], []]), ["n-a", "n-b"]);
  assert.deepEqual(of([["n-a", 3, null, {}], "n-x", null]), ["n-a"]);
  assert.deepEqual(of(undefined), []);
  assert.deepEqual(of("n-a"), []);
});

test("the spinner is cli-spinners 3.4.0's line, its interval and frames", () => {
  const { read } = load();
  const spinner = read("SPINNER");
  assert.equal(spinner.interval, 130);
  assert.deepEqual([...spinner.frames], ["-", "\\", "|", "/"]);
  const told = /\/\*[^*]*cli-spinners 3\.4\.0[^*]*\*\/\s*const SPINNER = /.exec(SOURCE);
  assert.ok(told && /\bline\b/.test(told[0]) && /MIT/.test(told[0]));
});

// the decode effect (page.js: decode) over a stand-in for Glitched Writer

/* a Glitched Writer stand-in that records what it was asked, and what its element showed when it was made (began).
   Its writer writes through textContent, as the library does with html and letterize off; it finishes at once
   (done), never (never), or keeps writing glyphs on every frame of the clock until it is paused, and once more on the
   frame after (stray: the library's last frame). */
function writerLike(time, { mode = "done" } = {}) {
  const made = [];
  return {
    made,
    create(node, options) {
      const writer = {
        node, options, paused: false, asked: [], began: node.textContent,
        write(text) {
          writer.asked.push(text);
          if (mode === "done") { node.textContent = text; return Promise.resolve({ status: "SUCCESS" }); }
          if (mode === "stray") {
            const frame = time.setInterval(() => {
              node.textContent = "#".repeat(text.length);
              if (writer.paused) time.clearInterval(frame);
            }, 16);
          }
          return new Promise(() => {});
        },
        pause() { writer.paused = true; },
      };
      made.push(writer);
      return writer;
    },
  };
}

test("with no library the text is simply there, at once", async () => {
  const { context, time } = load();
  const node = new Element("span");
  await context.decode(node, "keep data local");
  assert.equal(node.textContent, "keep data local");
  assert.equal(time.due.length, 0);
});

test("under reduced motion, and on an element holding another, the text is written at once and the library is never asked", async () => {
  const time = clock();
  const glitch = writerLike(time);
  const { context } = load({ glitch, time, reduce: true });
  const node = new Element("span");
  await context.decode(node, "keep data local");
  assert.equal(node.textContent, "keep data local");
  const moving = load({ glitch, time });
  const holder = new Element("p");
  holder.append(new Element("b"), "old");
  await moving.context.decode(holder, "trust no one");
  assert.equal(holder.textContent, "trust no one");
  assert.deepEqual(holder.children, []);
  assert.equal(glitch.made.length, 0);
});

test("the library writes text, not markup, as glyphs of the text's own shape that settle into it", async () => {
  const time = clock();
  const glitch = writerLike(time);
  const { context } = load({ glitch, time });
  const node = new Element("span");
  node.textContent = "before";
  const markup = "<img src=x onerror=alert(1)></script> 2 of 3";
  const done = context.decode(node, markup);
  assert.equal(node.textContent, "before");  // nothing changes until its turn
  await time.tick(0);
  // at its turn: the text's shape, each letter and digit a glyph, everything else as it is (nothing moves)
  const shaped = glitch.made[0].began;
  assert.equal(shaped.length, markup.length);
  assert.notEqual(shaped, markup);
  [...markup].forEach((char, at) => {
    if (/[A-Za-z0-9]/.test(char)) assert.match(shaped[at], /^[A-Z0-9#@&*=^_~<>]$/);
    else assert.equal(shaped[at], char);
  });
  await time.tick(700);
  await done;
  assert.equal(node.textContent, markup);
  assert.deepEqual(node.children, []);
  assert.ok(!Object.hasOwn(node, "innerHTML") && !Object.hasOwn(node, "outerHTML"));
  const [writer] = glitch.made;
  assert.equal(writer.node, node);
  assert.deepEqual(writer.asked, [markup]);
  const { options } = writer;
  assert.equal(options.html, false);
  assert.equal(options.letterize, false);
  assert.equal(options.ghostChance, 0);
  assert.equal(options.maxGhosts, 0);
  assert.match(options.glyphs, /^[A-Z0-9#@&*=^_~<>]+$/);
});

test("a decode ends within 600 ms whatever the library does, its own last frame included", async () => {
  for (const mode of ["never", "stray"]) {
    const time = clock();
    const glitch = writerLike(time, { mode });
    const { context } = load({ glitch, time });
    const node = new Element("span");
    let ended = false;
    context.decode(node, "communities decide").then(() => { ended = true; });
    await time.tick(600);
    assert.ok(ended, mode);
    assert.equal(node.textContent, "communities decide", mode);
    assert.ok(glitch.made[0].paused, mode);
    await time.tick(1000);
    assert.equal(node.textContent, "communities decide", mode);
  }
});

test("a decode asked to wait leaves its text as it is until its turn, and still ends within 600 ms of the call", async () => {
  const time = clock();
  const glitch = writerLike(time, { mode: "never" });
  const { context, read } = load({ glitch, time });
  const wait = read("DECODE_WAIT");
  assert.ok(wait > 0 && wait <= 200);
  const node = new Element("span");
  node.textContent = "a village grid";
  context.decode(node, "a village grid", 5000);
  await time.tick(wait - 1);
  assert.equal(glitch.made.length, 0);
  assert.equal(node.textContent, "a village grid");  // readable until its turn
  await time.tick(1);
  assert.equal(glitch.made.length, 1);
  assert.notEqual(glitch.made[0].began, "a village grid");  // its turn: glyphs of its shape
  assert.equal(glitch.made[0].began.length, "a village grid".length);
  await time.tick(600 - wait);  // 600 ms from the call, the wait included
  assert.equal(node.textContent, "a village grid");
});

test("a whole wave of labels decoded together has every text back within 600 ms of the call", async () => {
  for (const mode of ["never", "stray"]) {
    const time = clock();
    const glitch = writerLike(time, { mode });
    const { context, read } = load({ glitch, time });
    const wait = read("DECODE_WAIT");
    const labels = ["a shared ledger", "keep data local", "communities decide", "trust no one", "a village grid"];
    const nodes = labels.map((label) => {
      const node = new Element("span");
      node.textContent = label;
      return node;
    });
    // as the graph draws them: one after another within the wait (and one asked to wait far too long)
    nodes.forEach((node, at) => context.decode(node, labels[at], at === 4 ? 5000 : Math.round(wait * at / 3)));
    await time.tick(600);
    assert.deepEqual(nodes.map((node) => node.textContent), labels, mode);
    assert.ok(glitch.made.every((writer) => writer.paused), mode);
    await time.tick(1000);
    assert.deepEqual(nodes.map((node) => node.textContent), labels, mode);
  }
});

test("a decode that stops another still ends within 600 ms of its call", async () => {
  const time = clock();
  const glitch = writerLike(time, { mode: "stray" });
  const { context } = load({ glitch, time });
  const node = new Element("span");
  context.decode(node, "the first title");
  await time.tick(100);
  context.decode(node, "second");
  await time.tick(600);
  assert.equal(node.textContent, "second");
  await time.tick(1000);
  assert.equal(node.textContent, "second");
});

test("shows: an element already showing a text, with no decode under way in it", async () => {
  const time = clock();
  const { context } = load({ glitch: writerLike(time, { mode: "never" }), time });
  const node = new Element("span");
  node.textContent = "where do people stand";
  assert.equal(context.shows(node, "where do people stand"), true);
  assert.equal(context.shows(node, "something else"), false);
  context.decode(node, "where do people stand");  // under way, even to the same words
  assert.equal(context.shows(node, "where do people stand"), false);
  await time.tick(600);
  assert.equal(context.shows(node, "where do people stand"), true);
});

test("a second decode of one element stops the first, and its text is the one that stays", async () => {
  const time = clock();
  const glitch = writerLike(time, { mode: "stray" });
  const { context } = load({ glitch, time });
  const node = new Element("span");
  context.decode(node, "the first title");
  await time.tick(100);
  context.decode(node, "second");
  await time.tick(2000);
  assert.equal(node.textContent, "second");
  assert.ok(glitch.made[0].paused);
  const plain = load({ glitch: writerLike(time, { mode: "stray" }), time });
  // the library gone for the second: written at once, and kept over the first's last frame
  const other = new Element("span");
  plain.context.decode(other, "the first title");
  await time.tick(100);
  plain.context.GlitchedWriter = undefined;
  plain.context.decode(other, "second");
  assert.equal(other.textContent, "second");
  await time.tick(2000);
  assert.equal(other.textContent, "second");
});

test("of three decodes of one element in quick turn, the last is the one that stays, even for a moment", async () => {
  const time = clock();
  const { context } = load({ glitch: writerLike(time, { mode: "done" }), time });
  const node = new Element("span");
  context.decode(node, "the first title");
  await time.tick(1);  // its writer is done: its text is written again on a frame to come
  context.GlitchedWriter = undefined;
  context.decode(node, "second");  // at once, and again on a frame to come
  assert.equal(node.textContent, "second");
  context.GlitchedWriter = writerLike(time, { mode: "never" });
  context.decode(node, "third");
  await time.tick(34);  // the frames the first two waited for have come, and written nothing over the second
  assert.equal(node.textContent, "second");
  await time.tick(6);  // the third's turn: glyphs of its shape
  assert.equal(node.textContent.length, 5);
  assert.ok(!["second", "the first title", "third"].includes(node.textContent));
  await time.tick(2000);
  assert.equal(node.textContent, "third");
});

test("a long text is no text for the effect: it is written at once, and the library is never asked", async () => {
  const time = clock();
  const glitch = writerLike(time);
  const { context, read } = load({ glitch, time });
  const longest = read("DECODE_LONGEST");
  assert.ok(longest >= 60 && longest <= 160);
  const node = new Element("span");
  const long = "how does the group understand ".repeat(10);
  await context.decode(node, long);
  assert.equal(node.textContent, long);
  assert.equal(glitch.made.length, 0);
  const short = new Element("span");
  context.decode(short, "x".repeat(longest));
  await time.tick(700);
  assert.equal(glitch.made.length, 1);
});
