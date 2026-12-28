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
let file = null, requestedFile = null;
let revision = 0, requestedRevision = 0;
const running = get("run");
const statusEl = get("status");
const dialog = get("quote-dialog");
const inspector = get("inspector");
let issues = [], issueIndex = 0;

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
  get("open-file").disabled = name !== "ready";
}
function fail(message) {
  clearTimeout(timer);
  worker?.terminate();
  started = false;
  rerun = false;
  quote = null;
  inspector.hidden = true;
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
    } else if (requestedFile && (data.result.fileError || revision !== requestedRevision)) {
      // A file chosen before a keyboard edit must never replace newer input.
      if (data.result.fileError) notify(data.result.fileError);
      state("ready", "Python ready");
      rerun = false;
      run();
    } else {
      if (requestedFile && requestedFile !== file) {
        file = requestedFile;
        file.codec = data.result.codec;
        undo = null;
        source.value = pending = data.result.fileText;
        source.setSelectionRange(0, 0);
        source.scrollTop = source.scrollLeft = 0;
        paint();
      }
      last = pending;
      output(data.result);
      state("ready", "Python ready");
      markDirty();
      if (rerun) { rerun = false; run(); }
    }
  };
  timer = setTimeout(() => fail("Python took too long to start."), 45000);
}
function run(inputFile = file) {
  if (!started) return start();
  if (statusEl.dataset.state === "running") { rerun = true; return; }
  pending = source.value;
  requestedFile = inputFile;
  requestedRevision = revision;
  state("running", "Comparing");
  inspector.hidden = true;
  get("dirty").hidden = true;
  get("doc-state").textContent = "";
  get("summary").textContent = "";
  get("preview").hidden = true;
  get("undo").hidden = true;
  for (const id of ["justyaml", "pyyaml", "events"]) get(id).replaceChildren();
  get("count").textContent = "–";
  get("feedback").textContent = "Comparing…";
  get("feedback").hidden = false;
  document.querySelector("table").hidden = true;
  timer = setTimeout(() => fail("Run stopped after 4 seconds. Try a smaller input."), 4000);
  worker.postMessage(inputFile || pending);
}
function markDirty() {
  const changed = last !== null && source.value !== last;
  const current = !changed && statusEl.dataset.state === "ready";
  get("preview").hidden = !current || !quote;
  get("undo").hidden = !current || !undo;
  inspector.hidden = !current || !issues.length;
  get("dirty").hidden = !changed;
  get("doc-state").textContent = changed ? "Previous run" : "";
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
  const prefix = before.slice(before.lastIndexOf("\n") + 1).replace(/^\uFEFF/, "");
  get("cursor").textContent = "Ln " + line + ", Col " + (Array.from(prefix).length + 1);
}
function describeIssue() {
  if (!issues.length) return;
  const [line, column, word, legacy] = issues[issueIndex];
  const error = word === undefined;
  inspector.classList.toggle("error", error);
  get("issue-kind").textContent = error ? "Line " + line + ", Col " + column : "YAML 1.1";
  get("jump").textContent = error ? "Go to error" : word + " → " + legacy;
  get("jump").title = "Select in source at line " + line + ", column " + column;
  get("navigate").hidden = issues.length <= 1;
  get("issue-number").textContent = (issueIndex + 1) + " / " + issues.length;
}
function revealColumn(offset) {
  // Use the painted text itself to measure tabs, wide glyphs and font fallback.
  const walker = document.createTreeWalker(get("paint"), NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const node = walker.currentNode;
    if (offset < node.length) {
      const range = document.createRange();
      range.setStart(node, offset);
      range.setEnd(node, offset + 1);
      const x = range.getBoundingClientRect().left - source.getBoundingClientRect().left + source.scrollLeft;
      source.scrollLeft = x < source.clientWidth - 50 ? 0 : x - source.clientWidth / 3;
      break;
    }
    offset -= node.length;
  }
}
function goToIssue(delta) {
  if (inspector.hidden || source.value !== last) return;
  issueIndex = (issueIndex + issues.length + delta) % issues.length;
  describeIssue();
  const [line, column, word] = issues[issueIndex];
  // Parser columns count code points. Textarea offsets count UTF-16 code units.
  const lines = source.value.split("\n");
  const text = lines[line - 1] || "";
  const bom = Number(text.startsWith("\uFEFF"));
  const prefix = Array.from(text).slice(0, column - 1 + bom).join("");
  const start = lines.slice(0, line - 1).reduce((n, s) => n + s.length + 1, 0) + prefix.length;
  const length = word ? word.length : (Array.from(text.slice(prefix.length))[0] || "").length;
  source.focus({preventScroll: true});
  source.setSelectionRange(start, start + length);
  const height = parseFloat(getComputedStyle(source).lineHeight);
  source.scrollTop = (line - 0.5) * height - source.clientHeight / 2;
  syncScroll();
  revealColumn(start);
  syncScroll();
  position();
  source.scrollIntoView({block: "nearest"});
}
function paint() {
  revision++;
  const text = source.value;
  colorize(get("paint"), text + "\n");
  const count = text.split("\n").length;
  get("lines").textContent = Array.from({length: count}, (_, i) => i + 1).join("\n") + "\n";
  const size = get("size");
  size.textContent = file
    ? file.codec.toUpperCase() + " · " + atob(file.encoded).length + " bytes"
    : new TextEncoder().encode(text).length + " bytes";
  size.title = file ? file.name : "UTF-8 · LF";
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
  issues = data.errorPosition ? [data.errorPosition] : data.findings || [];
  issueIndex = 0;
  describeIssue();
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
  file = null;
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
get("jump").onclick = () => goToIssue(0);
get("next-issue").onclick = () => goToIssue(1);
get("prev-issue").onclick = () => goToIssue(-1);
get("cancel-quote").onclick = () => dialog.close();
get("apply-quote").onclick = () => {
  dialog.close();
  if (!quote || source.value !== last) return;
  undo = {text: last, file};
  if (file) file = {...file, encoded: quote.encoded};
  replaceSource(quote.text);
};
get("undo").onclick = () => {
  if (!undo || source.value !== last) return;
  const original = undo;
  undo = null;
  file = original.file;
  replaceSource(original.text);
};
source.addEventListener("input", () => {
  if (file) notify("Manual edits will download as UTF-8 with LF line endings.");
  file = null;
  undo = null;
  paint();
});
source.addEventListener("scroll", syncScroll);
document.addEventListener("selectionchange", position);
document.addEventListener("keydown", e => {
  if (e.key === "F8" && !inspector.hidden && !document.querySelector("dialog[open]")) {
    e.preventDefault();
    goToIssue(e.shiftKey ? -1 : 1);
  }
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
get("open-file").onclick = () => get("file-input").click();
get("file-input").onchange = event => {
  const selected = event.target.files[0];
  event.target.value = "";
  if (!selected) return;
  if (selected.size > 262144) return notify("Choose a file no larger than 256 KiB.");
  const before = revision;
  const reader = new FileReader();
  reader.onload = () => {
    if (revision !== before || running.disabled) return;
    run({name: selected.name, encoded: reader.result.split(",")[1]});
  };
  reader.onerror = () => notify("Could not read the selected file.");
  reader.readAsDataURL(selected);
};
get("download-yaml").onclick = () => {
  const link = document.createElement("a");
  const content = file ? Uint8Array.from(atob(file.encoded), ch => ch.charCodeAt(0)) : source.value;
  link.href = URL.createObjectURL(new Blob([content], {type:"text/yaml"}));
  link.download = file ? file.name.replace(/\.ya?ml$/i, "") + ".copy.yaml" : "example.yaml";
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
};
running.onclick = () => run();
example(active);
start();
