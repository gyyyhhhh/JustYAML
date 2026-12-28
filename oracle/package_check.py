import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

assert sys.flags.optimize == 0
with tempfile.TemporaryDirectory(dir=".cache") as tmp:
    subprocess.run([sys.executable, "-m", "build", "--no-isolation", "--outdir", tmp], check=True)
    wheel, = Path(tmp).glob("*.whl")
    archive, = Path(tmp).glob("*.tar.gz")
    with zipfile.ZipFile(wheel) as z:
        assert "justyaml/py.typed" in z.namelist()
        meta, = [p for p in z.namelist() if p.endswith("/METADATA")]
        assert b"Requires-Dist:" not in z.read(meta)
    script = ("import sys; sys.path.insert(0, sys.argv[1]); import justyaml; "
              "assert justyaml.load('test: NO') == {'test':'NO'}")
    subprocess.run([sys.executable, "-I", "-S", "-c", script, str(wheel.resolve())], check=True)
    dist = Path("dist")
    dist.mkdir(exist_ok=True)
    for item in (wheel, archive):
        os.replace(item, dist / item.name)
        print(item.name, (dist / item.name).stat().st_size, "bytes")
