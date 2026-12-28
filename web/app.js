"use strict";
const get = id => document.getElementById(id);
const source = get("source");
const snippets = {
  "Booleans": "# Shipping preferences\ncountry: NO\nexpress: yes\ntracking: on\n\n# Explicit types\ninsured: true\nquantity: 2\nregion: \"NO\"",
  "Workflow": "name: Build\non: [push, pull_request]  # Triggers\nenv:\n  COUNTRY: NO  # Norway\njobs:\n  build:\n    runs-on: ubuntu-latest\n    steps:\n      - run: echo ready",
  "Numbers": "permissions: 0644\noctal: 0o644\nhex: 0x1F\nscale: 1e3\nratio: 0.75",
  "Aliases": "defaults: &settings\n  retries: 3\n  debug: off\n\nworker: *settings\nscheduler: *settings",
  "Duplicate keys": "server:\n  host: localhost\n  port: 8080\n  port: 3000",
  "Block text": "summary: >-\n  This folds into\n  one line.\n\nnotes: |\n  Keep these\n  lines separate.\n",
  "Documents": "---\nname: first\nactive: yes\n...\n---\nname: second\nactive: true"
};
let active = Object.keys(snippets)[0];
let worker, pending, timer, toastTimer;
let started = false;
let rerun = false;
let last = null;
let quote = null;
let undo = null;
const running = get("run");
const statusEl = get("status");
const dialog = get("quote-dialog");

function notify(message) {
  const toast = get("toast");
  toast.hidden = false;
  toast.textContent = message;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { toast.hidden = true; }, 2400);
}
function state(name, message) {
  statusEl.dataset.state = name;
  statusEl.textContent = message;
  running.disabled = name === "running" || name === "loading";
}
function fail(message) {
  clearTimeout(timer);
  worker?.terminate();
  started = false;
  rerun = false;
  quote = null;
  get("preview").hidden = true;
  state("error", "Retry with Run");
  get("feedback").textContent = message;
  get("feedback").hidden = false;
  document.querySelector("table").hidden = true;
  get("count").textContent = "–";
  get("summary").textContent = "";
  get("doc-state").textContent = "Stopped";
  for (const id of ["justyaml", "pyyaml", "events"]) get(id).replaceChildren();
}
function start() {
  state("loading", "Loading Python");
  const embedded = get("runtime");
  const url = embedded ? URL.createObjectURL(new Blob([embedded.textContent], {type: "text/javascript"})) : "worker.js";
  worker = new Worker(url);
  if (embedded) URL.revokeObjectURL(url);
  worker.onerror = event => fail(event.message || "Unable to start the worker.");
  worker.onmessage = ({data}) => {
    clearTimeout(timer);
    if (data.failure) return fail(data.failure);
    if (data.started) {
      started = true;
      run();
    } else {
      last = pending;
      output(data.result);
      state("ready", "Python ready");
      markDirty();
      if (rerun) { rerun = false; run(); }
    }
  };
  timer = setTimeout(() => fail("Python took too long to start."), 45000);
}
function run() {
  if (!started) return start();
  if (statusEl.dataset.state === "running") { rerun = true; return; }
  pending = source.value;
  state("running", "Comparing");
  get("preview").hidden = true;
  get("undo").hidden = true;
  for (const id of ["justyaml", "pyyaml", "events"]) get(id).replaceChildren();
  get("count").textContent = "–";
  get("feedback").textContent = "Comparing…";
  get("feedback").hidden = false;
  document.querySelector("table").hidden = true;
  timer = setTimeout(() => fail("Run stopped after 4 seconds. Try a smaller input."), 4000);
  worker.postMessage(pending);
}
function markDirty() {
  const changed = last !== null && source.value !== last;
  const current = !changed && statusEl.dataset.state === "ready";
  get("preview").hidden = !current || !quote;
  get("undo").hidden = !current || !undo;
  get("doc-state").textContent = changed ? "Run to refresh" : "";
  for (const button of get("examples").children) {
    button.setAttribute("aria-pressed", String(snippets[button.textContent] === source.value));
  }
}

function token(value, css) {
  const span = document.createElement("span");
  span.textContent = value;
  span.className = css;
  return span;
}
const pattern = /"(?:[^"\\\n]|\\.)*"|'(?:[^'\n]|'')*'|#[^\n]*|[A-Za-z_][\w.-]*|-?\b\d[\w.+-]*/g;
function colorize(container, text, highlight = new Set()) {
  const parts = document.createDocumentFragment();
  let offset = 0;
  let scalarIndex = 0;
  if (text.length > 24000) {
    container.textContent = text;
    return;
  }
  for (const match of text.matchAll(pattern)) {
    const i = match.index, word = match[0];
    parts.append(text.slice(offset, i));
    offset = i + word.length;
    let css = "str";
    if (word[0] === "#") css = "comment";
    else if (text[offset] === ":") css = "key";
    else if (/^(true|false|null)$/i.test(word)) css = "bool";
    else if (/^-?[0-9]/.test(word)) css = "num";
    if (css !== "key" && highlight.has(scalarIndex++)) css += " mark";
    parts.append(token(word, css));
  }
  parts.append(text.slice(offset));
  container.replaceChildren(parts);
}
function syncScroll() {
  get("lines").scrollTop = get("paint").scrollTop = source.scrollTop;
  get("paint").scrollLeft = source.scrollLeft;
}
function position() {
  const before = source.value.slice(0, source.selectionStart);
  const line = before.split("\n").length;
  get("cursor").textContent = "Ln " + line + ", Col " + (before.length - before.lastIndexOf("\n"));
}
function paint() {
  const text = source.value;
  colorize(get("paint"), text + "\n");
  const count = text.split("\n").length;
  get("lines").textContent = Array.from({length: count}, (_, i) => i + 1).join("\n") + "\n";
  get("size").textContent = new TextEncoder().encode(text).length + " bytes";
  markDirty();
  position();
  syncScroll();
}

function showChanges(rows, total, invalid) {
  const feedback = get("feedback");
  const changes = get("changes");
  const count = get("count");
  count.textContent = invalid ? "–" : total;
  count.classList.toggle("zero", !rows.length && !invalid);
  changes.replaceChildren();
  feedback.hidden = Boolean(rows.length);
  document.querySelector("table").hidden = !rows.length;
  feedback.textContent = invalid ? "Resolve the parser error to compare both outputs." : "Both parsers produced the same JSON.";
  get("summary").textContent = total > rows.length ? "Showing the first " + rows.length : "";
  for (const [path, a, b] of rows) {
    const row = changes.insertRow();
    row.insertCell().textContent = path;
    for (const value of [a,b]) {
      const cell = row.insertCell();
      if (value === null) { cell.textContent = "Missing"; continue; }
      const [text, kind] = value;
      const label = document.createElement("small");
      label.textContent = kind;
      const css = {string: "str", boolean: "bool", number: "num"}[kind] || "";
      cell.append(token(text, css), label);
    }
  }
}
function output(data) {
  quote = data.quote;
  const invalid = Boolean(data.leftError || data.rightError);
  for (const [id, err] of [["justyaml",data.leftError], ["pyyaml",data.rightError]]) {
    const view = get(id);
    view.classList.toggle("error", Boolean(err));
    if (err) view.textContent = err;
    else colorize(view, data[id], new Set(data[id + "Marks"]));
    view.scrollTop = view.scrollLeft = 0;
  }
  get("events").textContent = data.events;
  showChanges(data.rows, data.count, invalid);
}
function showEvents(visible) {
  get("event-view").hidden = !visible;
  get("values").hidden = visible;
  get("show-values").setAttribute("aria-pressed", String(!visible));
  get("show-events").setAttribute("aria-pressed", String(visible));
}
function example(name) {
  active = name;
  undo = null;
  source.value = snippets[name];
  source.setSelectionRange(0,0);
  source.scrollTop = source.scrollLeft = 0;
  paint();
  if (started) run();
}
for (const name of Object.keys(snippets)) {
  const button = document.createElement("button");
  button.textContent = name;
  button.onclick = () => example(name);
  get("examples").append(button);
}
for (const button of document.querySelectorAll("[data-copy]")) {
  button.onclick = async () => {
    const content = get(button.dataset.copy);
    try {
      await navigator.clipboard.writeText(content.textContent);
      notify("Copied to clipboard");
    } catch {
      const range = document.createRange();
      range.selectNodeContents(content);
      getSelection().removeAllRanges();
      getSelection().addRange(range);
      notify("Text selected. Use your copy shortcut.");
    }
  };
}
function previewQuotes() {
  if (!quote || source.value !== last) return;
  const patch = get("patch");
  const detail = get("quote-detail");
  const error = quote.error || (quote.text.length > source.maxLength
    ? "Quoting would exceed the editor limit. Use a smaller input or the Python library." : "");
  patch.replaceChildren();
  patch.hidden = get("apply-quote").hidden = Boolean(error);
  if (error) {
    detail.textContent = error;
  } else {
    const before = last.split("\n");
    const after = quote.text.split("\n");
    const rows = document.createDocumentFragment();
    const noun = quote.count === 1 ? "string" : "strings";
    detail.textContent = "Add quotes around " + quote.count + " " + noun +
      " that YAML 1.1 may read as booleans. Only changed lines are shown.";
    for (let i = 0; i < after.length; i++) {
      if (before[i] === after[i]) continue;
      for (const [sign, line, css] of [["−", before[i], "before"], ["+", after[i], "after"]]) {
        const row = document.createElement("div");
        row.className = css;
        row.append(token((i + 1) + " " + sign, "patch-line"), token(line, "patch-code"));
        rows.append(row);
      }
    }
    patch.append(rows);
  }
  dialog.showModal();
  patch.scrollTop = 0;
}
function replaceSource(text) {
  const {scrollTop, scrollLeft} = source;
  source.value = text;
  source.setSelectionRange(0, 0);
  source.scrollTop = scrollTop;
  source.scrollLeft = scrollLeft;
  paint();
  run();
  source.focus({preventScroll:true});
}
get("preview").onclick = previewQuotes;
get("cancel-quote").onclick = () => dialog.close();
get("apply-quote").onclick = () => {
  dialog.close();
  if (!quote || source.value !== last) return;
  undo = last;
  replaceSource(quote.text);
};
get("undo").onclick = () => {
  if (!undo || source.value !== last) return;
  const original = undo;
  undo = null;
  replaceSource(original);
};
source.addEventListener("input", () => {
  undo = null;
  paint();
});
source.addEventListener("scroll", syncScroll);
document.addEventListener("selectionchange", position);
document.addEventListener("keydown", e => {
  if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && !running.disabled && !document.querySelector("dialog[open]")) {
    e.preventDefault();
    run();
  }
});
get("restore").onclick = () => example(active);
get("help").onclick = () => get("guide").showModal();
get("licenses").onclick = () => get("notices").showModal();
get("show-values").onclick = () => showEvents(false);
get("show-events").onclick = () => showEvents(true);
get("download-yaml").onclick = () => {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([source.value], {type:"text/yaml"}));
  link.download = "example.yaml";
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
};
running.onclick = run;
example(active);
start();
