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
let result = null;
let fileRead = 0;
const reportButtons = [get("copy-markdown"), get("copy-json")];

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
  if (name !== "ready") setExports(false);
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
  setExports(current);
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
// The editor is an overlay. Keep every code unit, including tabs and BOMs.
function painter(container, text) {
  const parts = document.createDocumentFragment();
  let offset = 0;
  return {
    span(start, end, css) {
      if (start > offset) parts.append(text.slice(offset, start));
      parts.append(token(text.slice(start, end), css));
      offset = end;
    },
    finish() {
      parts.append(text.slice(offset));
      container.replaceChildren(parts);
    }
  };
}

const jsonTokens = /"(?:[^"\\]|\\.)*"|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|true|false|null/g;
function colorJSON(container, text, marked) {
  const renderer = painter(container, text);
  let index = 0;
  for (const {index: start, 0: word} of text.matchAll(jsonTokens)) {
    const end = start + word.length;
    const key = text[end] === ":";
    let css = key ? "key" : word[0] === '"' ? "str" : /^[-\d]/.test(word) ? "num" : "bool";
    // Python's JSON encoder visits scalar values in this order, skipping keys.
    if (!key && marked.has(index++)) css += " mark";
    renderer.span(start, end, css);
  }
  renderer.finish();
}

function yamlWord(word, key) {
  if (word[0] === "&") return "anchor";
  if (word[0] === "*") return "alias";
  if (word[0] === "!") return "tag";
  if (key) return "key";
  if (/^(?:true|false|null|~)$/i.test(word)) return "bool";
  if (/^(?:0x[\da-fA-F]+|0o[0-7]+|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?|[-+]?\.(?:inf|nan))$/i.test(word)) return "num";
  return "str";
}

function quotedEnd(line, at, state) {
  if (!state.quote) state.quote = line[at++];
  while (at < line.length) {
    const c = line[at++];
    if (c === "\\" && state.quote === '"') {
      if (at < line.length) at++;
    } else if (c === state.quote) {
      if (c === "'" && line[at] === "'") at++;
      else { state.quote = ""; break; }
    }
  }
  return at;
}

function yamlLine(line, base, state, renderer) {
  let i = Number(line.startsWith("\uFEFF"));
  const marker = !state.quote && /^(?:---|\.\.\.)(?=[ \t]|$)/.test(line.slice(i));
  const indent = line.match(/^ */)[0].length;
  if (state.block !== null && !marker && (line.trim() === "" || indent > state.block)) {
    if (line.length) renderer.span(base, base + line.length, "str");
    return;
  }
  state.block = null;
  if (marker) {
    renderer.span(base + i, base + i + 3, "doc");
    i += 3;
  }
  while (i < line.length) {
    const start = i, c = line[i];
    if (state.quote || c === '"' || c === "'") {
      i = quotedEnd(line, i, state);
      renderer.span(base + start, base + i, line[i] === ":" ? "key" : "str");
      continue;
    }
    if (c === "#" && (!i || /[ \t\uFEFF]/.test(line[i - 1]))) {
      renderer.span(base + i, base + line.length, "comment");
      break;
    }
    if (" \t[]{},:".includes(c) || ("-?".includes(c) && /[ \t]/.test(line[i + 1]))) {
      i++;
      continue;
    }
    const verbatim = line.startsWith("!<", i) ? line.indexOf(">", i + 2) : -1;
    if (verbatim !== -1) i = verbatim + 1;
    else {
      while (i < line.length && !" \t[]{},".includes(line[i])) {
        if (line[i] === ":" && (i + 1 === line.length || " \t[]{},".includes(line[i + 1]))) break;
        i++;
      }
    }
    const word = line.slice(start, i);
    let after = i;
    while (line[after] === " " || line[after] === "\t") after++;
    let css = yamlWord(word, line[after] === ":");
    if (/^[|>](?:[+-][1-9]?|[1-9][+-]?)?$/.test(word) && (after === line.length || line[after] === "#")) {
      css = "block-head";
      const prefix = line.slice(0, start);
      state.block = prefix.trim() === "" ? indent - 1 : indent;
      if (prefix.includes(":")) state.block = prefix.match(/^ *(?:- +)*/)[0].length;
    }
    renderer.span(base + start, base + i, css);
  }
}

function colorYAML(container, text) {
  const renderer = painter(container, text);
  const state = {quote: "", block: null};
  let base = 0;
  for (const line of text.split("\n")) {
    yamlLine(line, base, state, renderer);
    base += line.length + 1;
  }
  renderer.finish();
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
  colorYAML(get("paint"), text + "\n");
  const count = text.split("\n").length;
  get("lines").textContent = Array.from({length: count}, (_, i) => i + 1).join("\n") + "\n";
  const size = get("size");
  size.textContent = file
    ? file.codec.toUpperCase() + " · " + file.bytes + " bytes"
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
    const pathButton = document.createElement("button");
    pathButton.textContent = path;
    pathButton.className = "path-link";
    pathButton.setAttribute("aria-haspopup", "dialog");
    pathButton.title = "Inspect this difference";
    pathButton.onclick = () => showDetail(path, a, b);
    row.insertCell().append(pathButton);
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
  result = data;
  quote = data.quote;
  issues = data.errorPosition ? [data.errorPosition] : data.findings || [];
  issueIndex = 0;
  describeIssue();
  const invalid = Boolean(data.leftError || data.rightError);
  for (const [id, err] of [["justyaml",data.leftError], ["pyyaml",data.rightError]]) {
    const view = get(id);
    view.classList.toggle("error", Boolean(err));
    if (err) view.textContent = err;
    else colorJSON(view, data[id], new Set(data[id + "Marks"]));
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
function setExports(current) {
  const available = current && result;
  get("download-json").disabled = !available || Boolean(result.leftError);
  get("download-events").disabled = !available || !result.events.startsWith("+STR");
  for (const button of reportButtons) {
    button.disabled = !available || Boolean(result.leftError || result.rightError);
  }
}

function describeCell(cell) {
  if (cell === null) return {type: "missing", text: "Missing", shortened: false};
  return {type: cell[1], text: cell[2] ?? cell[0], shortened: Boolean(cell[3])};
}

function showDetail(path, left, right) {
  get("difference-path").textContent = path;
  for (const [side, cell] of [["left", left], ["right", right]]) {
    const {type, text, shortened} = describeCell(cell);
    get(side + "-type").textContent = type + (shortened ? " · first 4,096 characters" : "");
    get(side + "-cell").textContent = text + (shortened ? "…" : "");
  }
  get("difference").showModal();
}

// Keep the Python-encoded spelling in both reports, including large integers.
function reportData() {
  const differences = result.rows.map(([path, left, right]) => ({
    path, justyaml: describeCell(left), pyyaml: describeCell(right)
  }));
  return {total: result.count, shown: differences.length, differences};
}

function markdownCode(text) {
  // Escape inline Markdown and table separators as well as HTML.
  const escaped = text.replace(/[&<>|\x60\n\r\t\\[\]*_~!]/g, ch => "&#" + ch.charCodeAt(0) + ";");
  return "<code>" + escaped + "</code>";
}

function markdownReport(data) {
  const lines = ["## JustYAML comparison", "", "Showing " + data.shown + " of " + data.total +
    " differences.", "", "| Path | JustYAML | PyYAML |", "| --- | --- | --- |"];
  const cell = item => markdownCode(item.text) + " (" + item.type + (item.shortened ? ", shortened" : "") + ")";
  for (const row of data.differences) {
    lines.push("| " + markdownCode(row.path) + " | " + cell(row.justyaml) + " | " + cell(row.pyyaml) + " |");
  }
  return lines.join("\n") + "\n";
}

async function copyText(text, content) {
  try {
    await navigator.clipboard.writeText(text);
    notify("Copied to clipboard");
  } catch {
    if (!content) {
      content = get("copy-report");
      content.textContent = text;
      get("copy-manually").showModal();
      content.focus();
    }
    const range = document.createRange();
    range.selectNodeContents(content);
    getSelection().removeAllRanges();
    getSelection().addRange(range);
    notify("Text selected. Use your copy shortcut.");
  }
}
for (const button of document.querySelectorAll("[data-copy]")) {
  button.onclick = () => {
    const content = get(button.dataset.copy);
    copyText(content.textContent, content);
  };
}
get("copy-markdown").onclick = () => copyText(markdownReport(reportData()));
get("copy-json").onclick = () => copyText(JSON.stringify(reportData(), null, 2));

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
  if (file) file = {...file, encoded: quote.encoded, bytes: atob(quote.encoded).length};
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
function openFile(selected) {
  if (!selected || get("open-file").disabled) return;
  if (selected.size > 262144) return notify("Choose a file no larger than 256 KiB.");
  const before = revision;
  const ticket = ++fileRead;
  const reader = new FileReader();
  reader.onload = () => {
    if (ticket !== fileRead || revision !== before || running.disabled) return;
    run({name: selected.name, bytes: selected.size, encoded: reader.result.split(",")[1]});
  };
  reader.onerror = () => notify("Could not read the selected file.");
  reader.readAsDataURL(selected);
}

get("file-input").onchange = event => {
  const selected = event.target.files[0];
  event.target.value = "";
  openFile(selected);
};

const dropZone = get("drop-zone");
function fileDrag(event) {
  return Array.from(event.dataTransfer.types).includes("Files");
}
document.addEventListener("dragover", event => {
  if (!fileDrag(event)) return;
  event.preventDefault();
  const inside = dropZone.contains(event.target) && !get("open-file").disabled;
  event.dataTransfer.dropEffect = inside ? "copy" : "none";
  dropZone.classList.toggle("dragging", inside);
});
dropZone.addEventListener("dragleave", event => {
  if (!dropZone.contains(event.relatedTarget)) dropZone.classList.remove("dragging");
});
document.addEventListener("drop", event => {
  dropZone.classList.remove("dragging");
  if (!fileDrag(event)) return;
  event.preventDefault();
  if (!dropZone.contains(event.target)) return;
  const files = event.dataTransfer.files;
  if (files.length !== 1 || !/\.ya?ml$/i.test(files[0].name)) {
    return notify("Drop one .yml or .yaml file.");
  }
  openFile(files[0]);
});

function download(content, suffix, type) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([content], {type}));
  const base = file ? file.name.replace(/\.ya?ml$/i, "") : "example";
  link.download = base + suffix;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

get("download-yaml").onclick = () => {
  const content = file ? Uint8Array.from(atob(file.encoded), ch => ch.charCodeAt(0)) : source.value;
  download(content, file ? ".copy.yaml" : ".yaml", "text/yaml");
};
get("download-json").onclick = () => download(result.justyaml + "\n", ".json", "application/json");
get("download-events").onclick = () => download(result.events + "\n", ".events.txt", "text/plain");
running.onclick = () => run();
example(active);
start();
