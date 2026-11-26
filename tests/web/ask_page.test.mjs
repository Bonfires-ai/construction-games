// The group page's own script (ask.html's last script) with page.js, run by node over a stand-in for the page's DOM:
// what it does when the graph comes, a node is pressed, an answer arrives (run from test_pages.py). The body is the
// page's own markup, parsed; the libraries are absent (a decode then writes at once) unless a test gives one. Every
// label, reading and sentence is invented.

import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const WEB = new URL("../../src/construction_games/web/", import.meta.url);
const SHARED = readFileSync(new URL("page.js", WEB), "utf8");
const HTML = readFileSync(new URL("ask.html", WEB), "utf8");
const OWN = [...HTML.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g)].at(-1)[1];
const BODY_HTML = HTML.slice(HTML.indexOf("<body>") + "<body>".length, HTML.indexOf("<script"));

/* an element: what the page's script and page.js use of one */
class Element {
  constructor(tag) {
    this.tagName = tag.toUpperCase();
    this.childNodes = [];
    this.attributes = {};
    this.className = "";
    this.own = "";
    this.parentElement = null;
    this.listeners = {};
    this.style = { setProperty(name, value) { this[name] = value; } };
    this.hidden = false;
    this.scrollTop = 0;
    this.scrolls = [];
    this.value = "";
    this.disabled = false;
  }
  get classList() {
    const self = this;
    const names = () => self.className.split(" ").filter(Boolean);
    return {
      add(...more) { self.className = [...new Set([...names(), ...more])].join(" "); },
      remove(...less) { self.className = names().filter((name) => !less.includes(name)).join(" "); },
      toggle(name, on) {
        const want = on === undefined ? !names().includes(name) : Boolean(on);
        if (want) this.add(name);
        else this.remove(name);
        return want;
      },
      contains(name) { return names().includes(name); },
    };
  }
  append(...children) { for (const child of children) this.insert(child); }
  insert(child) {
    // as the DOM does: anything that is not a node goes in as its text ("null" for null)
    const node = child instanceof Element ? child : { textContent: String(child) };
    if (node instanceof Element) {
      if (node.parentElement) node.remove();
      node.parentElement = this;
    }
    this.childNodes.push(node);
  }
  replaceChildren(...children) {
    for (const child of this.childNodes) if (child instanceof Element) child.parentElement = null;
    this.childNodes = [];
    this.own = "";
    this.append(...children);
  }
  remove() {
    if (!this.parentElement) return;
    const kin = this.parentElement.childNodes;
    kin.splice(kin.indexOf(this), 1);
    this.parentElement = null;
  }
  setAttribute(name, value) {
    this.attributes[name] = String(value);
    if (name === "id") this.id = String(value);
    if (name === "class") this.className = String(value);
  }
  getAttribute(name) { return Object.hasOwn(this.attributes, name) ? this.attributes[name] : null; }
  removeAttribute(name) { delete this.attributes[name]; }
  get children() { return this.childNodes.filter((child) => child instanceof Element); }
  get firstChild() { return this.childNodes[0] || null; }
  get textContent() { return this.own + this.childNodes.map((child) => child.textContent).join(""); }
  set textContent(value) {
    for (const child of this.childNodes) if (child instanceof Element) child.parentElement = null;
    this.own = String(value);
    this.childNodes = [];
  }
  addEventListener(name, run) { (this.listeners[name] = this.listeners[name] || []).push(run); }
  fire(name, event = {}) { for (const run of this.listeners[name] || []) run({ target: this, preventDefault() {}, ...event }); }
  click() { this.fire("click"); }
  get offsetHeight() { return this.tagName === "LI" ? 52 : this.tagName === "H2" ? 24 : 40; }
  get offsetWidth() { return 180; }
  get clientWidth() { return 400; }
  get isConnected() { return this.root() === PAGE.body; }
  root() { let at = this; while (at.parentElement) at = at.parentElement; return at; }
  scrollIntoView(options) { this.scrolls.push(options || {}); }
  focus(options) { PAGE.focused = this; this.focusedWith = options || {}; }
  matches(selector) {
    if (selector === ":focus-visible") return true;
    const [tag, ...wanted] = selector.split(".");
    return (!tag || this.tagName === tag.toUpperCase()) && wanted.every((name) => this.classList.contains(name));
  }
  closest(selector) {
    for (let at = this; at; at = at.parentElement) if (at.matches(selector)) return at;
    return null;
  }
  contains(other) {
    for (let at = other; at; at = at.parentElement) if (at === this) return true;
    return false;
  }
  getAnimations() { return []; }
  all() { return this.children.flatMap((child) => [child, ...child.all()]); }
  querySelectorAll(selector) {
    if (selector === ".quotation blockquote > .quoted") {
      return this.all().filter((node) => node.classList.contains("quoted") && node.parentElement.tagName === "BLOCKQUOTE");
    }
    if (/^[a-z]*(\.[\w-]+)+$|^[a-z]+$/.test(selector)) return this.all().filter((node) => node.matches(selector));
    throw new Error("a selector the stand-in does not know: " + selector);
  }
  querySelector(selector) { return this.querySelectorAll(selector)[0] || null; }
}

/* the page being run: its body and what has the focus */
const PAGE = { body: null, focused: null };

/* the page's body, parsed from its own markup (tags, attributes, text; &gt; and &amp;) */
function parsed(markup) {
  const body = new Element("body");
  const open = [body];
  for (const part of markup.matchAll(/<(\/?)([a-z0-9]+)([^>]*)>|([^<]+)/gi)) {
    const [, closing, tag, rest, text] = part;
    const at = open[open.length - 1];
    if (text !== undefined) {
      const plain = text.replace(/&gt;/g, ">").replace(/&lt;/g, "<").replace(/&amp;/g, "&");
      if (plain.trim()) at.append(plain);
      continue;
    }
    if (closing) {
      open.pop();
      continue;
    }
    const element = new Element(tag);
    for (const [, name, value] of rest.matchAll(/([\w-]+)(?:="([^"]*)")?/g)) {
      if (name === "hidden") element.hidden = true;
      else element.setAttribute(name, value === undefined ? "" : value);
    }
    at.append(element);
    open.push(element);
  }
  return body;
}

/* what a screen reader reads of node: its text, without what is hidden from it */
const heard = (node) => (node.hidden || node.getAttribute("aria-hidden") === "true" ? ""
  : node.own + node.childNodes.map((child) => (child instanceof Element ? heard(child) : child.textContent)).join(""));

const tick = (ms = 0) => new Promise((done) => setTimeout(done, ms));

/* a reply the test lets go of when it chooses */
function gate() {
  let open;
  const shut = new Promise((done) => { open = done; });
  return { shut, open };
}

const ANALYSED = "From the analysis made on 1 January 2026 at 10:00 UTC, which covers 3 people.";
const said = (state, words, sentiment) => ({ state, words, sentiment });
/* a made-up graph: two positions, a reason held under both, a meaning; on another topic, things said with no idea */
const GRAPH = {
  topics: ["decentralization", "ethereum", "cosmolocalism"],
  states: ["meaning", "position", "reason", "objection", "example", "condition", "link"],
  nodes: [
    { id: "n-m1", topic: "decentralization", kind: "meaning", label: "a shared ledger", holders: 2,
      said: [said("meaning", "a ledger we all keep", "neutral")] },
    { id: "n-p1", topic: "decentralization", kind: "position", label: "keep data local", holders: 3,
      said: [said("position", "keep it in the village", "in favour")] },
    { id: "n-p2", topic: "decentralization", kind: "position", label: "trust no one", holders: 1,
      said: [said("position", "nobody should hold the keys", "critical")] },
    { id: "n-r1", topic: "decentralization", kind: "reason", label: "communities decide", holders: 2,
      said: [said("reason", "the people there decide")] },
  ],
  edges: [{ parent: "n-p1", child: "n-r1", holders: 2 }, { parent: "n-p2", child: "n-r1", holders: 1 }],
  other: [{ id: "n-e0", topic: "ethereum", kind: "reason", count: 1, said: [said("reason", "it is slow")] }],
  spoke: { decentralization: 3, ethereum: 1, cosmolocalism: 0 },
  thick: 2,
  analysed: ANALYSED,
};
/* a made-up answer of three records: the account cites r1 and r2; r3 (the writer was given it) no paragraph cites */
const ANSWER = {
  sentences: ["Most of them hold their data should stay local.", "Some read it as a ledger.", "One trusts no one."],
  references: ["r1", "r2", "r3"],
  readings: [[said("position", "keep it in the village", "in favour")], [said("meaning", "a ledger we all keep")],
    [said("position", "nobody should hold the keys")]],
  nodes: [["n-p1", "n-r1"], ["n-m1"], ["n-p2"]],
  account: [
    { text: "Most of them want their data kept where they live.", references: ["r1"],
      quotations: [{ text: "Words a work holds.", work: "An invented work", passage: "§ 1" }] },
    { text: "Some read it as a shared ledger.", references: ["r2"], quotations: [] },
  ],
  activation: { grammar: "g-hash", records: ["r1", "r2", "r3"].map((reference) => ({ reference, constructions: ["cx-1"], contributions: 1 })) },
  counted: "Counts are of people.",
  analysed: "From the analysis made on 2 January 2026 at 10:00 UTC, which covers 3 people.",
};

/* the page run over the stand-in: at a width (wide: 1000 px and over), under reduced motion or not, with what the
   graph's and the question's routes reply (each held until the test lets it go, when it gives a gate) */
function page({ wide = true, reduce = false, graph = GRAPH, answer = ANSWER, graphGate = null, askGate = null,
  glitch } = {}) {
  PAGE.body = parsed(BODY_HTML);
  PAGE.focused = null;
  const errors = [];
  const media = { matches: wide, listeners: [], addEventListener(name, run) { if (name === "change") this.listeners.push(run); } };
  const asked = [];
  const document = {
    readyState: "complete",
    body: PAGE.body,
    documentElement: new Element("html"),
    fonts: { ready: Promise.resolve(), addEventListener() {} },
    getElementById: (id) => PAGE.body.all().find((node) => node.id === id) || null,
    createElement: (tag) => new Element(tag),
    createElementNS: (space, tag) => new Element(tag),
    addEventListener() {},
    get activeElement() { return PAGE.focused; },
  };
  const sizes = { "--node-width": "216px", "--node-gap": "36px", "--node-row-gap": "8px", "--node-indent": "26px",
    "--topic-gap": "30px" };
  const windowListeners = {};
  const context = vm.createContext({
    document,
    location: { pathname: "/ask" },
    getComputedStyle: () => ({ getPropertyValue: (name) => sizes[name] || "" }),
    matchMedia: (query) => (query === "(min-width: 1000px)" ? media
      : { matches: reduce && query === "(prefers-reduced-motion: reduce)", addEventListener() {} }),
    requestAnimationFrame: (run) => setTimeout(() => {
      try { run(0); } catch (error) { errors.push(error); }
    }, 0),
    setTimeout, clearTimeout, setInterval, clearInterval,
    sessionStorage: { getItem: () => null, setItem() {} },
    fetch: async (url, init) => {
      asked.push([init.method, url, init.body]);
      if (url === "/api/graph" && graphGate) await graphGate.shut;
      if (url === "/api/ask" && askGate) await askGate.shut;
      const body = url === "/api/graph" ? graph : answer;
      return { status: 200, json: async () => JSON.parse(JSON.stringify(body)) };
    },
    addEventListener: (name, run) => { (windowListeners[name] = windowListeners[name] || []).push(run); },
  });
  context.window = context;
  if (glitch) context.GlitchedWriter = glitch;
  vm.runInContext(SHARED, context);
  const titled = [];
  const decodeAll = context.decode;
  context.decode = (node, ...rest) => {
    if (node.id === "panel-words") titled.push(rest[0]);
    return decodeAll(node, ...rest);
  };
  vm.runInContext(OWN, context);
  const byId = document.getElementById;
  const nodes = () => byId("stage").all().filter((node) => node.tagName === "BUTTON" && node.classList.contains("node"));
  const node = (label) => nodes().find((button) => button.querySelector(".label").textContent === label);
  return {
    context, byId, nodes, node, asked, errors, titled,
    title: () => heard(byId("panel-title")).trim(),
    said: () => byId("panel-said").textContent,
    lit: () => nodes().filter((button) => button.classList.contains("lit")).map((button) => button.querySelector(".label").textContent),
    pressed: () => nodes().filter((button) => button.getAttribute("aria-pressed") === "true").map((button) => button.querySelector(".label").textContent),
    resize: () => { for (const run of windowListeners.resize || []) run(); },
    widen: (on) => {
      media.matches = on;
      for (const run of media.listeners) {
        try { run({ matches: on }); } catch (error) { errors.push(error); }
      }
    },
    ask: async (text) => {
      byId("question").value = text;
      byId("asking").fire("submit");
      await tick();
    },
  };
}

const settle = () => tick(20);

test("the page's markup holds every part the script fills", () => {
  const body = parsed(BODY_HTML);
  for (const id of ["pages", "asking", "question", "ask", "graph", "graph-notice", "stage", "panel", "panel-title",
    "panel-words", "panel-name", "panel-said", "to-graph", "notice", "intro", "readings", "answer"]) {
    assert.ok(body.all().some((node) => node.id === id), id);
  }
});

test("the graph is drawn once, asked for once; the bar says which analysis it is from", async () => {
  const run = page();
  await settle();
  assert.deepEqual(run.asked.map(([method, url]) => [method, url]), [["GET", "/api/graph"]]);
  assert.deepEqual(run.nodes().map((button) => button.querySelector(".label").textContent),
    ["a shared ledger", "keep data local", "communities decide", "trust no one", "other things said"]);
  assert.equal(run.byId("analysed-line").textContent, ANALYSED);
  // a node is named by its kind, its label and how many hold it; the marks are for the eye
  assert.equal(heard(run.node("keep data local")), "Where people stand, keep data local, 3 of 3 people");
  assert.equal(run.node("keep data local").querySelector(".held").textContent, "●●● 3/3" + "3 of 3 people");
  assert.equal(heard(run.node("other things said")), "Because, other things said, 1 reading");
  // a curve from each node to the parent it is drawn under, and a dashed one from its other parent
  const paths = run.byId("stage").all().filter((node) => node.tagName === "PATH");
  assert.equal(paths.length, 6);
  assert.deepEqual(paths.filter((path) => path.getAttribute("stroke-dasharray")).length, 1);
  assert.ok(paths.every((path) => path.getAttribute("d")));
  assert.deepEqual(run.errors, []);
});

test("nothing is laid out before the graph comes, whatever asks for it", async () => {
  const graphGate = gate();
  const run = page({ graphGate });
  run.resize();
  run.widen(false);
  run.widen(true);
  await settle();  // a font has come (fonts.ready), a resize and a width's change asked for a layout
  assert.deepEqual(run.errors, []);
  graphGate.open();
  await settle();
  assert.equal(run.nodes().length, 5);
  assert.ok(run.byId("stage").all().filter((node) => node.tagName === "LI").every((item) => item.style.top));
  assert.deepEqual(run.errors, []);
});

test("pressing a node shows what people said there under its description; pressing it again lets it go", async () => {
  const run = page();
  await settle();
  const decide = run.node("communities decide");
  decide.click();
  assert.deepEqual(run.pressed(), ["communities decide"]);
  assert.equal(run.title(), "Because · communities decide · 2 of 3 people");
  assert.equal(run.byId("intro").hidden, true);
  assert.equal(run.byId("readings").hidden, false);
  assert.ok(run.byId("readings").textContent.includes("“the people there decide”"));
  // its other parent is a line that selects that parent
  const also = run.byId("readings").all().find((node) => node.classList.contains("also-under"));
  assert.equal(also.textContent, "also under trust no one");
  decide.click();
  assert.deepEqual(run.pressed(), []);
  assert.equal(run.byId("intro").hidden, false);
  assert.equal(run.title(), "How to read this page");
  also.click();
  assert.deepEqual(run.pressed(), ["trust no one"]);
});

test("a hidden live copy of the title line says what the panel now shows, once a change, never the glyphs", async () => {
  // a decode that never settles: the visible words stay glyphs
  const glitch = { create: (node) => ({ write: (text) => { node.textContent = "#".repeat(text.length); return new Promise(() => {}); }, pause() {} }) };
  const run = page({ glitch });
  await tick(700);  // the labels' own decode is over (stopped within 600 ms of the call)
  const live = run.byId("panel-said");
  assert.equal(live.getAttribute("role"), "status");
  assert.ok(live.classList.contains("sr"));
  run.node("keep data local").click();
  await settle();
  assert.match(run.byId("panel-words").textContent, /^#+$/);  // the eye sees it decode
  assert.equal(run.said(), "Where people stand · keep data local · 3 of 3 people");
  assert.equal(run.title(), "Where people stand · keep data local · 3 of 3 people");  // its name is the plain words
  run.node("keep data local").click();
  await settle();
  assert.equal(run.said(), "How to read this page");
  assert.equal(run.byId("panel-words").getAttribute("aria-hidden"), "true");
});

test("at 1000 px and over a press leaves the focus on the node, and offers no way back to it", async () => {
  const run = page({ wide: true });
  await settle();
  const local = run.node("keep data local");
  local.focus();
  local.click();
  assert.equal(PAGE.focused, local);
  assert.equal(run.byId("to-graph").hidden, true);
  assert.equal(run.said(), "Where people stand · keep data local · 3 of 3 people");
});

test("under 1000 px a press moves the focus to the panel's title, and a button there takes it back to the node", async () => {
  for (const reduce of [false, true]) {
    const run = page({ wide: false, reduce });
    await settle();
    const local = run.node("keep data local");
    local.click();
    const title = run.byId("panel-title");
    assert.equal(PAGE.focused, title, String(reduce));
    assert.equal(title.getAttribute("tabindex"), "-1");
    assert.equal(title.focusedWith.preventScroll, true);  // the panel is brought into view by its own scroll
    assert.equal(run.title(), "Where people stand · keep data local · 3 of 3 people");
    assert.notEqual(run.said(), run.title());  // the focus says it: the live copy does not say it twice
    assert.equal(run.byId("panel").scrolls.at(-1).behavior, reduce ? "auto" : "smooth");
    const back = run.byId("to-graph");
    assert.equal(back.hidden, false);
    assert.equal(back.textContent, "Back to the graph");
    back.click();
    assert.equal(PAGE.focused, local);
    assert.equal(JSON.stringify(local.scrolls.at(-1)), JSON.stringify({ block: "center", behavior: reduce ? "auto" : "smooth" }));
    assert.deepEqual(run.pressed(), ["keep data local"]);  // the panel still shows it
    local.click();  // let go: no way back, the panel says so
    assert.equal(back.hidden, true);
    assert.equal(run.said(), "How to read this page");
  }
});

test("the panel is a tab stop at 1000 px and over and not under, and the way back follows the width", async () => {
  const wide = page({ wide: true });
  await settle();
  assert.equal(wide.byId("panel").getAttribute("tabindex"), "0");
  wide.node("trust no one").click();
  wide.widen(false);
  assert.equal(wide.byId("panel").getAttribute("tabindex"), null);
  assert.equal(wide.byId("to-graph").hidden, false);
  wide.widen(true);
  assert.equal(wide.byId("panel").getAttribute("tabindex"), "0");
  assert.equal(wide.byId("to-graph").hidden, true);
  const narrow = page({ wide: false });
  await settle();
  assert.equal(narrow.byId("panel").getAttribute("tabindex"), null);
  assert.deepEqual([...wide.errors, ...narrow.errors], []);
});

test("an answer comes under its question and lights the nodes of the records it shows, never of one it does not", async () => {
  const askGate = gate();
  const run = page({ askGate });
  await settle();
  await run.ask("where do people stand");
  assert.ok(run.byId("answer").textContent.includes("The group's agent is writing"));
  assert.equal(run.title(), "where do people stand");
  run.node("trust no one").click();  // a node pressed while the agent writes: its readings stand in the answer's place
  assert.equal(run.byId("answer").hidden, true);
  askGate.open();
  await settle();
  assert.equal(run.title(), "where do people stand");
  assert.equal(run.said(), "where do people stand");
  assert.deepEqual(run.pressed(), []);
  assert.equal(run.byId("answer").hidden, false);
  assert.equal(run.byId("answer").all().filter((node) => node.classList.contains("para")).length, 2);
  // r3 is given to the writer but no paragraph cites it: "trust no one" (its node alone) is not lit
  assert.deepEqual(run.lit(), ["a shared ledger", "keep data local", "communities decide"]);
  assert.ok(!run.byId("answer").textContent.includes("One trusts no one."));
  assert.equal(heard(run.node("keep data local")), "Where people stand, keep data local, 3 of 3 people, the answer rests on it");
  assert.equal(heard(run.node("trust no one")), "Where people stand, trust no one, 1 of 3 people");
  assert.equal(run.byId("analysed-line").textContent, ANSWER.analysed);
  // every lit node leads to a record
  for (const label of run.lit()) {
    run.node(label).click();
    assert.equal(run.byId("answer").all().filter((node) => node.classList.contains("found")).length, 1, label);
    run.node(label).click();
  }
});

test("an answer that comes while its place was hidden is shown a frame before it is filled", async () => {
  const askGate = gate();
  const run = page({ askGate });
  await settle();
  await run.ask("where do people stand");
  run.node("trust no one").click();
  askGate.open();
  for (let round = 0; round < 30; round += 1) await Promise.resolve();  // the reply's promises, no frame yet
  assert.equal(run.byId("answer").hidden, false);
  assert.equal(run.byId("answer").all().filter((node) => node.classList.contains("para")).length, 0);
  await settle();
  assert.equal(run.byId("answer").all().filter((node) => node.classList.contains("para")).length, 2);
});

test("a lit node pressed keeps the answer and brings the record that counts it into view, its set opened", async () => {
  for (const wide of [true, false]) {
    const run = page({ wide });
    await settle();
    await run.ask("where do people stand");
    await settle();
    const sets = run.byId("answer").all().filter((node) => node.classList.contains("records"));
    assert.equal(sets.length, 2);
    assert.ok(sets.every((set) => !set.open), "closed until asked for, at every width");
    const before = run.titled.length;
    run.node("a shared ledger").click();
    assert.deepEqual(run.pressed(), ["a shared ledger"]);
    assert.equal(run.byId("answer").hidden, false);
    const [found] = run.byId("answer").all().filter((node) => node.classList.contains("found"));
    assert.ok(found && found.textContent.includes("Some read it as a ledger."));
    assert.ok(found.scrolls.length >= 1);
    assert.deepEqual(sets.map((set) => Boolean(set.open)), [false, true]);
    assert.equal(run.title(), "where do people stand");
    assert.equal(run.titled.length, before);  // the unchanged question is not decoded again
    assert.equal(PAGE.focused === run.byId("panel-title"), !wide);  // under 1000 px the focus goes to the panel
  }
});

test("a node the answer does not rest on shows its readings, and a way back to the answer", async () => {
  const run = page();
  await settle();
  await run.ask("where do people stand");
  await settle();
  run.node("trust no one").click();
  assert.equal(run.byId("answer").hidden, true);
  assert.equal(run.title(), "Where people stand · trust no one · 1 of 3 people");
  const back = run.byId("readings").all().find((node) => node.textContent === "Back to the answer");
  back.focus();
  back.click();  // it takes itself away: the focus goes to the panel's title, which says the question
  assert.equal(run.byId("answer").hidden, false);
  assert.deepEqual(run.pressed(), []);
  assert.equal(run.title(), "where do people stand");
  assert.equal(PAGE.focused, run.byId("panel-title"));
});

test("a paragraph pointed at, or focused from the keyboard, marks the nodes it rests on while it is held", async () => {
  const run = page();
  await settle();
  await run.ask("where do people stand");
  await settle();
  const [first] = run.byId("answer").all().filter((node) => node.classList.contains("para"));
  const account = first.children[0];
  const linked = () => run.nodes().filter((button) => button.classList.contains("linked")).map((button) => button.querySelector(".label").textContent);
  account.fire("pointerenter", { pointerType: "mouse" });
  assert.deepEqual(linked(), ["keep data local", "communities decide"]);
  account.fire("pointerleave", { pointerType: "mouse" });
  assert.deepEqual(linked(), []);
  account.fire("focusin", { target: account.children[0] });
  assert.deepEqual(linked(), ["keep data local", "communities decide"]);
});

test("a graph with no idea sorted says so and draws its other things said; with nothing, the words alone", async () => {
  const others = page({ graph: { ...GRAPH, nodes: [], edges: [] } });
  await settle();
  assert.deepEqual(others.nodes().map(heard), ["Because, other things said, 1 reading"]);
  assert.equal(others.byId("graph-notice").hidden, false);
  assert.equal(heard(others.byId("graph-notice")), "Nothing has been sorted into ideas yet.");
  const nothing = page({ graph: { ...GRAPH, nodes: [], edges: [], other: [] } });
  await settle();
  assert.equal(nothing.nodes().length, 0);
  assert.equal(heard(nothing.byId("graph-notice")), "Nothing has been sorted into ideas yet.");
  assert.deepEqual([...others.errors, ...nothing.errors], []);
});

test("nothing the page writes is the text of null or undefined", async () => {
  const run = page();
  await settle();
  run.node("trust no one").click();
  await run.ask("where do people stand");
  await settle();
  run.node("trust no one").click();
  const texts = PAGE.body.all().flatMap((node) => node.childNodes.filter((child) => !(child instanceof Element)));
  assert.ok(!texts.some((child) => ["null", "undefined"].includes(child.textContent)));
});
