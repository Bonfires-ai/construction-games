"use strict";

/* What the three pages share. Every piece of text goes in with textContent (or as a text node). */

const TRY_AGAIN = "Try again in a moment";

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

/* one line of a person's tree: the state's word above the person's own words, set at its depth */
function treeLine(row, ...more) {
  const depth = Math.max(0, Math.min(4, Number(row.depth) || 0));
  return el("li", { className: "d" + depth },
    el("span", { className: "state", text: STATE_WORDS[row.state] || row.state }),
    el("span", { className: "words", text: "“" + row.words + "”" }),
    ...more);
}

/* a quotation of a work, set apart: its words, then the work and the passage */
function quotation(text, work, passage) {
  return el("figure", { className: "quotation" },
    el("blockquote", { text }),
    el("figcaption", { text: [work, passage].filter(Boolean).join(", ") }));
}
