"use strict";

// The fragment contains only LF-normalized editor text. Never copy a local
// file path, file metadata, credentials or query parameters into a link.
function setupSharing(ui, app, loadText, copyText, notify) {
  const maxURL = 8192;
  const offline = location.protocol === "file:";
  const limit = ui.source.maxLength;
  let published = null;
  let request = 0;

  function base64URL(bytes) {
    const binary = String.fromCharCode(...bytes);
    return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  }

  function unpack(token) {
    if (token.length > maxURL || !/^[\w-]+$/.test(token)) throw new Error();
    const raw = atob(token.replace(/-/g, "+").replace(/_/g, "/"));
    const bytes = Uint8Array.from(raw, ch => ch.charCodeAt(0));
    if (base64URL(bytes) !== token) throw new Error();
    return bytes;
  }

  async function decompress(token) {
    const stream = new Blob([unpack(token)]).stream().pipeThrough(new DecompressionStream("deflate-raw"));
    const reader = stream.getReader();
    // Decode incrementally to bound expansion before allocating a full result.
    // A leading BOM is part of the source and must survive a round trip.
    const decoder = new TextDecoder("utf-8", {fatal: true, ignoreBOM: true});
    let text = "";
    try {
      while (true) {
        const {done, value} = await reader.read();
        text += decoder.decode(value, {stream: !done});
        if (text.length > limit) throw new RangeError();
        if (done) return text;
      }
    } finally {
      await reader.cancel().catch(() => {});
    }
  }

  async function restore() {
    const ticket = ++request;
    const revision = app.revision;
    const hash = location.hash;
    if (!hash.startsWith("#s=")) return;
    try {
      const text = await decompress(hash.slice(3));
      if (ticket !== request || revision !== app.revision || hash !== location.hash) return;
      published = text.replace(/\r\n?/g, "\n");
      loadText(published);
    } catch (error) {
      if (ticket === request) notify(error instanceof RangeError
        ? "This shared text exceeds the editor limit."
        : "Could not open this link. Check the fragment and browser compression support.");
    }
  }

  function replaceHash(hash) {
    try {
      history.replaceState(history.state, "", hash || location.href.split("#")[0]);
    } catch {
      // Some local-file contexts restrict History. The copied fragment still works.
    }
  }

  function edited() {
    if (published !== null && ui.source.value !== published) {
      published = null;
      if (location.hash.startsWith("#s=")) replaceHash("");
    }
  }

  ui.share.onclick = async () => {
    const source = ui.source.value;
    const ticket = ++request;
    const tooLong = "Too long for a link. Use Download source instead.";
    try {
      const stream = new Blob([source]).stream().pipeThrough(new CompressionStream("deflate-raw"));
      const bytes = new Uint8Array(await new Response(stream).arrayBuffer());
      if (source !== ui.source.value || ticket !== request) return;
      if (bytes.length > maxURL) return notify(tooLong);
      const hash = "#s=" + base64URL(bytes);
      const link = offline ? hash : location.origin + location.pathname + hash;
      if (link.length > maxURL) return notify(tooLong);
      published = source;
      replaceHash(hash);
      await copyText(link, null, offline ? "Copy local fragment" : "Copy share link",
        offline ? "Fragment copied. Append it to a local JustYAML URL." : "Share link copied");
    } catch {
      notify("Share links need browser compression support. Use Download source instead.");
    }
  };
  window.addEventListener("hashchange", restore);
  return {restore, edited};
}
