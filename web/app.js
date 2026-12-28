"use strict";

(() => {
  const byId = id => document.getElementById(id);

  const ui = {
    source: byId("source"),
    paint: byId("paint"),
    lines: byId("lines"),
    dropZone: byId("drop-zone"),
    run: byId("run"),
    status: byId("status"),
    examples: byId("examples"),
    openFile: byId("open-file"),
    fileInput: byId("file-input"),
    preview: byId("preview"),
    undo: byId("undo"),
    restore: byId("restore"),
    downloadYaml: byId("download-yaml"),
    downloadJson: byId("download-json"),
    downloadEvents: byId("download-events"),
    inspector: byId("inspector"),
    issueKind: byId("issue-kind"),
    jump: byId("jump"),
    navigate: byId("navigate"),
    issueNumber: byId("issue-number"),
    prevIssue: byId("prev-issue"),
    nextIssue: byId("next-issue"),
    cursor: byId("cursor"),
    dirty: byId("dirty"),
    size: byId("size"),
    showValues: byId("show-values"),
    showEvents: byId("show-events"),
    docState: byId("doc-state"),
    values: byId("values"),
    eventView: byId("event-view"),
    justyaml: byId("justyaml"),
    pyyaml: byId("pyyaml"),
    events: byId("events"),
    count: byId("count"),
    summary: byId("summary"),
    feedback: byId("feedback"),
    changes: byId("changes"),
    table: document.querySelector("table"),
    copyMarkdown: byId("copy-markdown"),
    copyJson: byId("copy-json"),
    quoteDialog: byId("quote-dialog"),
    quoteDetail: byId("quote-detail"),
    patch: byId("patch"),
    cancelQuote: byId("cancel-quote"),
    applyQuote: byId("apply-quote"),
    difference: byId("difference"),
    differencePath: byId("difference-path"),
    leftType: byId("left-type"),
    leftCell: byId("left-cell"),
    rightType: byId("right-type"),
    rightCell: byId("right-cell"),
    copyManually: byId("copy-manually"),
    copyReport: byId("copy-report"),
    guide: byId("guide"),
    notices: byId("notices"),
    help: byId("help"),
    licenses: byId("licenses"),
    toast: byId("toast"),
    runtime: byId("runtime")
  };

  const SNIPPETS = {
    "Booleans": "# Shipping preferences\ncountry: NO\nexpress: yes\ntracking: on\n\n# Explicit types\ninsured: true\nquantity: 2\nregion: \"NO\"",
    "Workflow": "name: Build\non: [push, pull_request]  # Triggers\nenv:\n  COUNTRY: NO  # Norway\njobs:\n  build:\n    runs-on: ubuntu-latest\n    steps:\n      - run: echo ready",
    "Numbers": "permissions: 0644\noctal: 0o644\nhex: 0x1F\nscale: 1e3\nratio: 0.75",
    "Aliases": "defaults: &settings\n  retries: 3\n  debug: off\n\nworker: *settings\nscheduler: *settings",
    "Duplicate keys": "server:\n  host: localhost\n  port: 8080\n  port: 3000",
    "Block text": "summary: >-\n  This folds into\n  one line.\n\nnotes: |\n  Keep these\n  lines separate.\n",
    "Documents": "---\nname: first\nactive: yes\n...\n---\nname: second\nactive: true"
  };

  const REPORT_BUTTONS = [ui.copyMarkdown, ui.copyJson];
  const OUTPUT_PANES = [ui.justyaml, ui.pyyaml, ui.events];
  const JSON_TOKENS = /"(?:[^"\\]|\\.)*"|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|true|false|null/g;
  const ENCODER = new TextEncoder();

  const app = {
    active: Object.keys(SNIPPETS)[0],
    worker: null,
    started: false,
    rerun: false,
    pending: null,
    last: null,
    quote: null,
    undo: null,
    file: null,
    requestedFile: null,
    revision: 0,
    requestedRevision: 0,
    issues: [],
    issueIndex: 0,
    result: null,
    fileRead: 0,
    timer: null,
    toastTimer: null
  };

  /* ── Feedback & Status ─────────────────────────────────────────────── */

  function notify(message) {
    ui.toast.hidden = false;
    ui.toast.textContent = message;
    clearTimeout(app.toastTimer);
    app.toastTimer = setTimeout(() => { ui.toast.hidden = true; }, 2400);
  }

  function setExports(current) {
    const available = Boolean(current && app.result);
    ui.downloadJson.disabled = !available || Boolean(app.result.leftError);
    ui.downloadEvents.disabled = !available || !app.result.events.startsWith("+STR");
    const disableReports = !available || Boolean(app.result.leftError || app.result.rightError);
    for (const button of REPORT_BUTTONS) button.disabled = disableReports;
  }

  function setStatus(name, message) {
    ui.status.dataset.state = name;
    ui.status.textContent = message;
    ui.run.disabled = name === "running" || name === "loading";
    ui.openFile.disabled = name !== "ready";
    if (name !== "ready") setExports(false);
  }

  function clearOutputs(feedbackMessage, docState) {
    ui.inspector.hidden = true;
    ui.preview.hidden = true;
    ui.table.hidden = true;
    ui.count.textContent = "–";
    ui.summary.textContent = "";
    ui.docState.textContent = docState;
    ui.feedback.textContent = feedbackMessage;
    ui.feedback.hidden = false;
    for (const pane of OUTPUT_PANES) pane.replaceChildren();
  }

  function fail(message) {
    clearTimeout(app.timer);
    app.worker?.terminate();
    app.started = false;
    app.rerun = false;
    app.quote = null;
    setStatus("error", "Retry with Run");
    clearOutputs(message, "Stopped");
  }

  /* ── Worker Lifecycle ──────────────────────────────────────────────── */

  function startWorker() {
    setStatus("loading", "Loading Python");
    const url = ui.runtime
      ? URL.createObjectURL(new Blob([ui.runtime.textContent], {type: "text/javascript"}))
      : "worker.js";
    app.worker = new Worker(url);
    if (ui.runtime) URL.revokeObjectURL(url);
    app.worker.onerror = event => fail(event.message || "Unable to start the worker.");
    app.worker.onmessage = handleWorkerMessage;
    app.timer = setTimeout(() => fail("Python took too long to start."), 45000);
  }

  function handleWorkerMessage({data}) {
    clearTimeout(app.timer);
    if (data.failure) return fail(data.failure);
    if (data.started) {
      app.started = true;
      runComparison();
      return;
    }
    if (app.requestedFile && (data.result.fileError || app.revision !== app.requestedRevision)) {
      // A file chosen before a keyboard edit must never replace newer input.
      if (data.result.fileError) notify(data.result.fileError);
      setStatus("ready", "Python ready");
      app.rerun = false;
      runComparison();
      return;
    }
    if (app.requestedFile && app.requestedFile !== app.file) {
      app.file = app.requestedFile;
      app.file.codec = data.result.codec;
      app.undo = null;
      ui.source.value = app.pending = data.result.fileText;
      ui.source.setSelectionRange(0, 0);
      ui.source.scrollTop = ui.source.scrollLeft = 0;
      paintEditor();
    }
    app.last = app.pending;
    renderResult(data.result);
    setStatus("ready", "Python ready");
    markDirty();
    if (app.rerun) {
      app.rerun = false;
      runComparison();
    }
  }

  function runComparison(inputFile = app.file) {
    if (!app.started) return startWorker();
    if (ui.status.dataset.state === "running") {
      app.rerun = true;
      return;
    }
    app.pending = ui.source.value;
    app.requestedFile = inputFile;
    app.requestedRevision = app.revision;
    setStatus("running", "Comparing");
    ui.dirty.hidden = true;
    ui.undo.hidden = true;
    clearOutputs("Comparing…", "");
    app.timer = setTimeout(() => fail("Run stopped after 4 seconds. Try a smaller input."), 4000);
    app.worker.postMessage(inputFile || app.pending);
  }

  function markDirty() {
    const changed = app.last !== null && ui.source.value !== app.last;
    const current = !changed && ui.status.dataset.state === "ready";
    setExports(current);
    ui.preview.hidden = !current || !app.quote;
    ui.undo.hidden = !current || !app.undo;
    ui.inspector.hidden = !current || !app.issues.length;
    ui.dirty.hidden = !changed;
    ui.docState.textContent = changed ? "Previous run" : "";
    for (const button of ui.examples.children) {
      button.setAttribute("aria-pressed", String(SNIPPETS[button.textContent] === ui.source.value));
    }
  }

  /* ── Syntax Highlighters (YAML Editor + JSON Output) ──────────────── */

  function token(value, css) {
    const span = document.createElement("span");
    span.textContent = value;
    span.className = css;
    return span;
  }

  // The editor is an overlay. Keep every code unit, including tabs and BOMs.
  function createPainter(container, text) {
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

  function colorJSON(container, text, marked) {
    const renderer = createPainter(container, text);
    let index = 0;
    for (const {index: start, 0: word} of text.matchAll(JSON_TOKENS)) {
      const end = start + word.length;
      const isKey = text[end] === ":";
      let css = isKey ? "key" : word[0] === '"' ? "str" : /^[-\d]/.test(word) ? "num" : "bool";
      // Python's JSON encoder visits scalar values in this order, skipping keys.
      if (!isKey && marked.has(index++)) css += " mark";
      renderer.span(start, end, css);
    }
    renderer.finish();
  }

  function yamlWordClass(word, isKey) {
    if (word[0] === "&") return "anchor";
    if (word[0] === "*") return "alias";
    if (word[0] === "!") return "tag";
    if (isKey) return "key";
    if (/^(?:true|false|null|~)$/i.test(word)) return "bool";
    if (/^(?:0x[\da-fA-F]+|0o[0-7]+|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?|[-+]?\.(?:inf|nan))$/i.test(word)) {
      return "num";
    }
    return "str";
  }

  function scanQuotedEnd(line, at, state) {
    if (!state.quote) state.quote = line[at++];
    while (at < line.length) {
      const ch = line[at++];
      if (ch === "\\" && state.quote === '"') {
        if (at < line.length) at++;
      } else if (ch === state.quote) {
        if (ch === "'" && line[at] === "'") at++;
        else {
          state.quote = "";
          break;
        }
      }
    }
    return at;
  }

  function highlightYamlLine(line, base, state, renderer) {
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
      const start = i;
      const ch = line[i];
      if (state.quote || ch === '"' || ch === "'") {
        i = scanQuotedEnd(line, i, state);
        renderer.span(base + start, base + i, line[i] === ":" ? "key" : "str");
        continue;
      }
      if (ch === "#" && (!i || /[ \t\uFEFF]/.test(line[i - 1]))) {
        renderer.span(base + i, base + line.length, "comment");
        break;
      }
      if (" \t[]{},:".includes(ch) || ("-?".includes(ch) && /[ \t]/.test(line[i + 1]))) {
        i++;
        continue;
      }
      const verbatim = line.startsWith("!<", i) ? line.indexOf(">", i + 2) : -1;
      if (verbatim !== -1) {
        i = verbatim + 1;
      } else {
        while (i < line.length && !" \t[]{},".includes(line[i])) {
          if (line[i] === ":" && (i + 1 === line.length || " \t[]{},".includes(line[i + 1]))) break;
          i++;
        }
      }
      const word = line.slice(start, i);
      let after = i;
      while (line[after] === " " || line[after] === "\t") after++;
      let css = yamlWordClass(word, line[after] === ":");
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
    const renderer = createPainter(container, text);
    const state = {quote: "", block: null};
    let base = 0;
    for (const line of text.split("\n")) {
      highlightYamlLine(line, base, state, renderer);
      base += line.length + 1;
    }
    renderer.finish();
  }

  /* ── Editor Painting & Source Location Navigation ──────────────────── */

  function syncScroll() {
    ui.lines.scrollTop = ui.paint.scrollTop = ui.source.scrollTop;
    ui.paint.scrollLeft = ui.source.scrollLeft;
  }

  function updateCursor() {
    const before = ui.source.value.slice(0, ui.source.selectionStart);
    const line = before.split("\n").length;
    const prefix = before.slice(before.lastIndexOf("\n") + 1).replace(/^\uFEFF/, "");
    ui.cursor.textContent = "Ln " + line + ", Col " + (Array.from(prefix).length + 1);
  }

  function describeIssue() {
    if (!app.issues.length) return;
    const [line, column, word, legacy] = app.issues[app.issueIndex];
    const isError = word === undefined;
    ui.inspector.classList.toggle("error", isError);
    ui.issueKind.textContent = isError ? "Line " + line + ", Col " + column : "YAML 1.1";
    ui.jump.textContent = isError ? "Go to error" : word + " → " + legacy;
    ui.jump.title = "Select in source at line " + line + ", column " + column;
    ui.navigate.hidden = app.issues.length <= 1;
    ui.issueNumber.textContent = (app.issueIndex + 1) + " / " + app.issues.length;
  }

  function revealColumn(offset) {
    // Use the painted text itself to measure tabs, wide glyphs and font fallback.
    const walker = document.createTreeWalker(ui.paint, NodeFilter.SHOW_TEXT);
    while (walker.nextNode()) {
      const node = walker.currentNode;
      if (offset < node.length) {
        const range = document.createRange();
        range.setStart(node, offset);
        range.setEnd(node, offset + 1);
        const x = range.getBoundingClientRect().left - ui.source.getBoundingClientRect().left + ui.source.scrollLeft;
        ui.source.scrollLeft = x < ui.source.clientWidth - 50 ? 0 : x - ui.source.clientWidth / 3;
        break;
      }
      offset -= node.length;
    }
  }

  function goToIssue(delta) {
    if (ui.inspector.hidden || ui.source.value !== app.last) return;
    app.issueIndex = (app.issueIndex + app.issues.length + delta) % app.issues.length;
    describeIssue();
    const [line, column, word] = app.issues[app.issueIndex];
    // Parser columns count code points. Textarea offsets count UTF-16 code units.
    const lines = ui.source.value.split("\n");
    const text = lines[line - 1] || "";
    const bom = Number(text.startsWith("\uFEFF"));
    const prefix = Array.from(text).slice(0, column - 1 + bom).join("");
    const start = lines.slice(0, line - 1).reduce((n, s) => n + s.length + 1, 0) + prefix.length;
    const length = word ? word.length : (Array.from(text.slice(prefix.length))[0] || "").length;
    ui.source.focus({preventScroll: true});
    ui.source.setSelectionRange(start, start + length);
    const height = parseFloat(getComputedStyle(ui.source).lineHeight);
    ui.source.scrollTop = (line - 0.5) * height - ui.source.clientHeight / 2;
    syncScroll();
    revealColumn(start);
    syncScroll();
    updateCursor();
    ui.source.scrollIntoView({block: "nearest"});
  }

  function paintEditor() {
    app.revision++;
    const text = ui.source.value;
    colorYAML(ui.paint, text + "\n");
    const count = text.split("\n").length;
    ui.lines.textContent = Array.from({length: count}, (_, i) => i + 1).join("\n") + "\n";
    ui.size.textContent = app.file
      ? app.file.codec.toUpperCase() + " · " + app.file.bytes + " bytes"
      : ENCODER.encode(text).length + " bytes";
    ui.size.title = app.file ? app.file.name : "UTF-8 · LF";
    markDirty();
    updateCursor();
    syncScroll();
  }

  /* ── Comparison Results & Reports ──────────────────────────────────── */

  function describeCell(cell) {
    if (cell === null) return {type: "missing", text: "Missing", shortened: false};
    return {type: cell[1], text: cell[2] ?? cell[0], shortened: Boolean(cell[3])};
  }

  function showDifferenceDetail(path, left, right) {
    ui.differencePath.textContent = path;
    for (const [typeEl, cellEl, cell] of [
      [ui.leftType, ui.leftCell, left],
      [ui.rightType, ui.rightCell, right]
    ]) {
      const {type, text, shortened} = describeCell(cell);
      typeEl.textContent = type + (shortened ? " · first 4,096 characters" : "");
      cellEl.textContent = text + (shortened ? "…" : "");
    }
    ui.difference.showModal();
  }

  function renderDifferences(rows, total, invalid) {
    ui.count.textContent = invalid ? "–" : total;
    ui.count.classList.toggle("zero", !rows.length && !invalid);
    ui.changes.replaceChildren();
    ui.feedback.hidden = Boolean(rows.length);
    ui.table.hidden = !rows.length;
    ui.feedback.textContent = invalid
      ? "Resolve the parser error to compare both outputs."
      : "Both parsers produced the same JSON.";
    ui.summary.textContent = total > rows.length ? "Showing the first " + rows.length : "";

    for (const [path, left, right] of rows) {
      const row = ui.changes.insertRow();
      const pathButton = document.createElement("button");
      pathButton.textContent = path;
      pathButton.className = "path-link";
      pathButton.setAttribute("aria-haspopup", "dialog");
      pathButton.title = "Inspect this difference";
      pathButton.onclick = () => showDifferenceDetail(path, left, right);
      row.insertCell().append(pathButton);

      for (const value of [left, right]) {
        const cell = row.insertCell();
        if (value === null) {
          cell.textContent = "Missing";
          continue;
        }
        const [text, kind] = value;
        const label = document.createElement("small");
        label.textContent = kind;
        const css = {string: "str", boolean: "bool", number: "num"}[kind] || "";
        cell.append(token(text, css), label);
      }
    }
  }

  function renderResult(data) {
    app.result = data;
    app.quote = data.quote;
    app.issues = data.errorPosition ? [data.errorPosition] : data.findings || [];
    app.issueIndex = 0;
    describeIssue();
    const invalid = Boolean(data.leftError || data.rightError);
    for (const [key, view, err] of [
      ["justyaml", ui.justyaml, data.leftError],
      ["pyyaml", ui.pyyaml, data.rightError]
    ]) {
      view.classList.toggle("error", Boolean(err));
      if (err) view.textContent = err;
      else colorJSON(view, data[key], new Set(data[key + "Marks"]));
      view.scrollTop = view.scrollLeft = 0;
    }
    ui.events.textContent = data.events;
    renderDifferences(data.rows, data.count, invalid);
  }

  function toggleEventView(visible) {
    ui.eventView.hidden = !visible;
    ui.values.hidden = visible;
    ui.showValues.setAttribute("aria-pressed", String(!visible));
    ui.showEvents.setAttribute("aria-pressed", String(visible));
  }

  function loadExample(name) {
    app.active = name;
    app.undo = null;
    app.file = null;
    ui.source.value = SNIPPETS[name];
    ui.source.setSelectionRange(0, 0);
    ui.source.scrollTop = ui.source.scrollLeft = 0;
    paintEditor();
    if (app.started) runComparison();
  }

  // Keep the Python-encoded spelling in both reports, including large integers.
  function buildReportData() {
    const differences = app.result.rows.map(([path, left, right]) => ({
      path,
      justyaml: describeCell(left),
      pyyaml: describeCell(right)
    }));
    return {total: app.result.count, shown: differences.length, differences};
  }

  function escapeMarkdownCode(text) {
    const escaped = text.replace(/[&<>|\x60\n\r\t\\[\]*_~!]/g, ch => "&#" + ch.charCodeAt(0) + ";");
    return "<code>" + escaped + "</code>";
  }

  function formatMarkdownReport(data) {
    const lines = [
      "## JustYAML comparison",
      "",
      "Showing " + data.shown + " of " + data.total + " differences.",
      "",
      "| Path | JustYAML | PyYAML |",
      "| --- | --- | --- |"
    ];
    const formatCell = item =>
      escapeMarkdownCode(item.text) + " (" + item.type + (item.shortened ? ", shortened" : "") + ")";
    for (const row of data.differences) {
      lines.push(
        "| " + escapeMarkdownCode(row.path) + " | " + formatCell(row.justyaml) + " | " + formatCell(row.pyyaml) + " |"
      );
    }
    return lines.join("\n") + "\n";
  }

  async function copyText(text, content) {
    try {
      await navigator.clipboard.writeText(text);
      notify("Copied to clipboard");
    } catch {
      if (!content) {
        content = ui.copyReport;
        content.textContent = text;
        ui.copyManually.showModal();
        content.focus();
      }
      const range = document.createRange();
      range.selectNodeContents(content);
      getSelection().removeAllRanges();
      getSelection().addRange(range);
      notify("Text selected. Use your copy shortcut.");
    }
  }

  /* ── Quoting Preview & File I/O ────────────────────────────────────── */

  function openQuotePreview() {
    if (!app.quote || ui.source.value !== app.last) return;
    const error = app.quote.error || (app.quote.text.length > ui.source.maxLength
      ? "Quoting would exceed the editor limit. Use a smaller input or the Python library."
      : "");
    ui.patch.replaceChildren();
    ui.patch.hidden = ui.applyQuote.hidden = Boolean(error);
    if (error) {
      ui.quoteDetail.textContent = error;
    } else {
      const before = app.last.split("\n");
      const after = app.quote.text.split("\n");
      const rows = document.createDocumentFragment();
      const noun = app.quote.count === 1 ? "string" : "strings";
      ui.quoteDetail.textContent = "Add quotes around " + app.quote.count + " " + noun +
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
      ui.patch.append(rows);
    }
    ui.quoteDialog.showModal();
    ui.patch.scrollTop = 0;
  }

  function replaceSource(text) {
    const {scrollTop, scrollLeft} = ui.source;
    ui.source.value = text;
    ui.source.setSelectionRange(0, 0);
    ui.source.scrollTop = scrollTop;
    ui.source.scrollLeft = scrollLeft;
    paintEditor();
    runComparison();
    ui.source.focus({preventScroll: true});
  }

  function openLocalFile(selected) {
    if (!selected || ui.openFile.disabled) return;
    if (selected.size > 262144) return notify("Choose a file no larger than 256 KiB.");
    const before = app.revision;
    const ticket = ++app.fileRead;
    const reader = new FileReader();
    reader.onload = () => {
      if (ticket !== app.fileRead || app.revision !== before || ui.run.disabled) return;
      runComparison({name: selected.name, bytes: selected.size, encoded: reader.result.split(",")[1]});
    };
    reader.onerror = () => notify("Could not read the selected file.");
    reader.readAsDataURL(selected);
  }

  function downloadFile(content, suffix, type) {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([content], {type}));
    const base = app.file ? app.file.name.replace(/\.ya?ml$/i, "") : "example";
    link.download = base + suffix;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  }

  /* ── Event Wiring & Boot ───────────────────────────────────────────── */

  for (const name of Object.keys(SNIPPETS)) {
    const button = document.createElement("button");
    button.textContent = name;
    button.onclick = () => loadExample(name);
    ui.examples.append(button);
  }

  for (const button of document.querySelectorAll("[data-copy]")) {
    button.onclick = () => {
      const content = byId(button.dataset.copy);
      copyText(content.textContent, content);
    };
  }

  ui.copyMarkdown.onclick = () => copyText(formatMarkdownReport(buildReportData()));
  ui.copyJson.onclick = () => copyText(JSON.stringify(buildReportData(), null, 2));

  ui.preview.onclick = openQuotePreview;
  ui.jump.onclick = () => goToIssue(0);
  ui.nextIssue.onclick = () => goToIssue(1);
  ui.prevIssue.onclick = () => goToIssue(-1);
  ui.cancelQuote.onclick = () => ui.quoteDialog.close();

  ui.applyQuote.onclick = () => {
    ui.quoteDialog.close();
    if (!app.quote || ui.source.value !== app.last) return;
    app.undo = {text: app.last, file: app.file};
    if (app.file) {
      app.file = {...app.file, encoded: app.quote.encoded, bytes: atob(app.quote.encoded).length};
    }
    replaceSource(app.quote.text);
  };

  ui.undo.onclick = () => {
    if (!app.undo || ui.source.value !== app.last) return;
    const original = app.undo;
    app.undo = null;
    app.file = original.file;
    replaceSource(original.text);
  };

  ui.source.addEventListener("input", () => {
    if (app.file) notify("Manual edits will download as UTF-8 with LF line endings.");
    app.file = null;
    app.undo = null;
    paintEditor();
  });
  ui.source.addEventListener("scroll", syncScroll);
  document.addEventListener("selectionchange", updateCursor);

  document.addEventListener("keydown", event => {
    if (document.querySelector("dialog[open]")) return;
    if (event.key === "F8" && !ui.inspector.hidden) {
      event.preventDefault();
      goToIssue(event.shiftKey ? -1 : 1);
    }
    if (event.key === "Enter" && (event.ctrlKey || event.metaKey) && !ui.run.disabled) {
      event.preventDefault();
      runComparison();
    }
  });

  ui.restore.onclick = () => loadExample(app.active);
  ui.help.onclick = () => ui.guide.showModal();
  ui.licenses.onclick = () => ui.notices.showModal();
  ui.showValues.onclick = () => toggleEventView(false);
  ui.showEvents.onclick = () => toggleEventView(true);
  ui.openFile.onclick = () => ui.fileInput.click();
  ui.run.onclick = () => runComparison();

  ui.fileInput.onchange = event => {
    const selected = event.target.files[0];
    event.target.value = "";
    openLocalFile(selected);
  };

  const isFileDrag = event => Array.from(event.dataTransfer.types).includes("Files");

  document.addEventListener("dragover", event => {
    if (!isFileDrag(event)) return;
    event.preventDefault();
    const inside = ui.dropZone.contains(event.target) && !ui.openFile.disabled;
    event.dataTransfer.dropEffect = inside ? "copy" : "none";
    ui.dropZone.classList.toggle("dragging", inside);
  });

  ui.dropZone.addEventListener("dragleave", event => {
    if (!ui.dropZone.contains(event.relatedTarget)) ui.dropZone.classList.remove("dragging");
  });

  document.addEventListener("drop", event => {
    ui.dropZone.classList.remove("dragging");
    if (!isFileDrag(event)) return;
    event.preventDefault();
    if (!ui.dropZone.contains(event.target)) return;
    const files = event.dataTransfer.files;
    if (files.length !== 1 || !/\.ya?ml$/i.test(files[0].name)) {
      return notify("Drop one .yml or .yaml file.");
    }
    openLocalFile(files[0]);
  });

  ui.downloadYaml.onclick = () => {
    const content = app.file
      ? Uint8Array.from(atob(app.file.encoded), ch => ch.charCodeAt(0))
      : ui.source.value;
    downloadFile(content, app.file ? ".copy.yaml" : ".yaml", "text/yaml");
  };
  ui.downloadJson.onclick = () => downloadFile(app.result.justyaml + "\n", ".json", "application/json");
  ui.downloadEvents.onclick = () => downloadFile(app.result.events + "\n", ".events.txt", "text/plain");

  loadExample(app.active);
  startWorker();
})();
