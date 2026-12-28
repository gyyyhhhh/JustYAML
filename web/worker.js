// One Python interpreter per worker. User input crosses the boundary as a string argument.
const root = self.assetRoot || new URL("./", self.location.href).href;
importScripts(root + "pyodide.js");

async function initialize() {
  const runtime = await loadPyodide({indexURL: root});
  const [pkg, comparison] = await Promise.all([
    fetch(root + "justyaml.zip").then(r => r.arrayBuffer()),
    fetch(root + "compare.py").then(r => r.text()),
    runtime.loadPackage("pyyaml")
  ]);
  runtime.unpackArchive(pkg, "zip");
  runtime.runPython(comparison);
  const compare = runtime.globals.get("compare");
  const compareFile = runtime.globals.get("compare_file");
  self.onmessage = ({data}) => {
    try {
      const response = typeof data === "string" ? compare(data) : compareFile(data.encoded);
      self.postMessage({result: JSON.parse(response)});
    } catch (error) {
      self.postMessage({failure: error.message});
    }
  };
  self.postMessage({started: true});
}
initialize().catch(error => self.postMessage({failure: error.message}));
