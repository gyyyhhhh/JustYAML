// Resolve Pyodide's fixed asset names from the embedded distribution on file://.
self.assetRoot = "https://local.invalid/";
const files = ASSET_TABLE;
const nativeImport = self.importScripts.bind(self);
function bytes(path) {
  const name = new URL(path, self.assetRoot).pathname.slice(1);
  if (!Object.hasOwn(files, name)) throw new Error("Missing bundled asset " + name);
  const raw = atob(files[name]);
  return Uint8Array.from(raw, ch => ch.charCodeAt(0));
}
self.fetch = async request => {
  const path = request.url || String(request);
  const mime = path.endsWith(".wasm") ? "application/wasm" : "application/octet-stream";
  return new Response(bytes(path), {headers: {"Content-Type": mime}});
};
self.importScripts = (...paths) => {
  for (const path of paths) {
    const url = URL.createObjectURL(new Blob([bytes(path)], {type: "text/javascript"}));
    try { nativeImport(url); } finally { URL.revokeObjectURL(url); }
  }
};
