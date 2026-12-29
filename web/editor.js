"use strict";

function setupEditor(ui, createPainter, notify) {
  const source = ui.source;

  function yamlWordClass(word, isKey) {
    if (word[0] === "&") return "anchor";
    if (word[0] === "*") return "alias";
    if (word[0] === "!") return "tag";
    if (isKey) return "key";
    if (/^(?:true|false|null|~)$/i.test(word)) return "bool";
    if (/^(?:0x[\da-fA-F]+|0o[0-7]+|[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?|[-+]?\.(?:inf|nan))$/i.test(word)) {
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

  // Keep the overlay text byte-for-byte aligned with the textarea. Only the
  // visible lines need token elements. Cache the state before the viewport
  // so a keystroke near the end of a long block needn't scan it from line 1.
  const discard = {span() {}};
  let cache = {prefix: "", line: 0, quote: "", block: null};
  let count = 0;
  let frame = 0;
  let painted = null;
  let top = 0;
  let left = 0;

  function colorYAML(text, rows) {
    const large = text.length > 8192;
    const height = parseFloat(getComputedStyle(source).lineHeight);
    const first = large ? Math.min(rows.length - 1, Math.max(0, Math.floor(source.scrollTop / height) - 10)) : 0;
    const last = large ? Math.min(rows.length, Math.ceil((source.scrollTop + source.clientHeight) / height) + 10) : rows.length;
    const state = {quote: "", block: null};
    let offset = 0;
    let index = 0;
    if (cache.line <= first && text.startsWith(cache.prefix)) {
      offset = cache.prefix.length;
      index = cache.line;
      state.quote = cache.quote;
      state.block = cache.block;
    }
    for (; index < first && index < rows.length; index++) {
      highlightYamlLine(rows[index], offset, state, discard);
      offset += rows[index].length + 1;
    }
    cache = {line: index, prefix: text.slice(0, offset), ...state};
    const renderer = createPainter(ui.paint, text + "\n", offset);
    // Also bound DOM work for a single very long flow collection.
    const longest = large ? rows.reduce((n, line) => Math.max(n, line.length), 0) : 0;
    const units = longest / source.scrollWidth;
    const low = Math.max(0, source.scrollLeft * units - 96);
    const high = (source.scrollLeft + source.clientWidth) * units + 96;
    const viewport = {span(start, end, css) {
      if (end >= offset + low && start <= offset + high) renderer.span(start, end, css);
    }};
    for (; index < last && index < rows.length; index++) {
      const line = rows[index];
      highlightYamlLine(line, offset, state, large ? viewport : renderer);
      offset += line.length + 1;
    }
    ui.paint.style.setProperty("--above", first * height + "px");
    ui.paint.style.setProperty("--below", (rows.length - last) * height + "px");
    renderer.finish(offset);
  }

  function syncScroll() {
    ui.lines.scrollTop = ui.paint.scrollTop = source.scrollTop;
    ui.paint.scrollLeft = source.scrollLeft;
  }

  function paint() {
    if (frame) cancelAnimationFrame(frame);
    frame = 0;
    const text = source.value;
    if (text === painted && top === source.scrollTop && left === source.scrollLeft) return;
    const rows = text.split("\n");
    if (count !== rows.length) {
      count = rows.length;
      ui.lines.textContent = Array.from({length: count}, (_, i) => i + 1).join("\n") + "\n";
      ui.lines.style.width = count > 999 ? (String(count).length + 2) + "ch" : "";
    }
    colorYAML(text, rows);
    painted = text;
    top = source.scrollTop;
    left = source.scrollLeft;
    syncScroll();
  }

  function schedule() {
    if (!frame) frame = requestAnimationFrame(paint);
  }

  source.addEventListener("scroll", () => {
    syncScroll();
    if (source.value.length > 8192 && (Math.abs(source.scrollTop - top) > 120
        || Math.abs(source.scrollLeft - left) > 160)) schedule();
  });

  // Inserting thousands of lines through Chromium's typing command generates
  // a separate edit for every line break. Make a large paste or indent one
  // replacement with a single, reversible before/after pair.
  let bulk = null;
  function snapshot() {
    const {value, selectionStart, selectionEnd, selectionDirection, scrollTop, scrollLeft} = source;
    return {value, selectionStart, selectionEnd, selectionDirection, scrollTop, scrollLeft};
  }

  function restoreBulk(redo) {
    if (!bulk) return false;
    const [before, after] = bulk;
    if (source.value !== (redo ? before : after).value) return false;
    const target = redo ? after : before;
    source.value = target.value;
    source.setSelectionRange(target.selectionStart, target.selectionEnd, target.selectionDirection);
    source.scrollTop = target.scrollTop;
    source.scrollLeft = target.scrollLeft;
    source.dispatchEvent(new Event("input", {bubbles: true}));
    return true;
  }

  function multiline(text) {
    return text && text.length > 256 && text.split("\n", 65).length === 65;
  }

  function insert(start, end, text, selection) {
    if (source.value.length - (end - start) + text.length > source.maxLength) {
      return notify("This edit would exceed the editor limit.");
    }
    const before = snapshot();
    source.setSelectionRange(start, end);
    // A native edit retains browser undo history where supported.
    const batch = multiline(text) || multiline(before.value.slice(start, end));
    if (batch || !document.execCommand?.("insertText", false, text)) {
      source.setRangeText(text, start, end, "end");
      source.dispatchEvent(new Event("input", {bubbles: true}));
    }
    if (selection) {
      source.setSelectionRange(...selection, before.selectionDirection);
      source.scrollTop = before.scrollTop;
    }
    if (batch) bulk = [before, snapshot()];
  }

  source.addEventListener("beforeinput", event => {
    if (!event.cancelable || event.isComposing || !multiline(event.data)) return;
    if (event.inputType === "insertText" || event.inputType === "insertFromPaste") {
      event.preventDefault();
      insert(source.selectionStart, source.selectionEnd, event.data.replace(/\r\n?/g, "\n"));
    }
  });

  function indent(text, start, end, from, unindent) {
    if (start === end && !unindent) return insert(start, end, "  ");
    // A selection ending at column one excludes the next line.
    const stop = text.indexOf("\n", Math.max(start, end - 1));
    const to = stop < 0 ? text.length : stop;
    const lines = text.slice(from, to).split("\n");
    const changed = lines.map(line => unindent ? line.replace(/^ {1,2}/, "") : "  " + line);
    const result = changed.join("\n");
    const shift = result.length - (to - from);
    if (!shift) return;
    const first = Math.max(from, start + changed[0].length - lines[0].length);
    const last = Math.max(from + result.length - changed.at(-1).length, end + shift);
    insert(from, to, result, [start === from ? from : first, last]);
  }

  let leave = false;
  source.addEventListener("blur", () => { leave = false; });
  source.addEventListener("keydown", event => {
    if (event.isComposing || event.altKey) return;
    if (event.ctrlKey || event.metaKey) {
      const key = event.key.toLowerCase();
      if ((key === "z" || key === "y") && restoreBulk(event.shiftKey || key === "y")) {
        event.preventDefault();
      }
      return;
    }
    if (event.key === "Shift") return;
    const leaving = leave && event.key === "Tab";
    leave = event.key === "Escape";
    if (leave) return notify("Press Tab or Shift+Tab to leave the editor.");
    if (leaving || (event.key !== "Tab" && event.key !== "Enter")) return;
    event.preventDefault();
    const {value, selectionStart: start, selectionEnd: end} = source;
    const from = value.slice(0, start).lastIndexOf("\n") + 1;
    if (event.key === "Enter") insert(start, end, "\n" + value.slice(from, start).match(/^ */)[0]);
    else indent(value, start, end, from, event.shiftKey);
  });
  function reset() {
    bulk = null;
    paint();
  }
  return {paint, schedule, reset, syncScroll};
}
