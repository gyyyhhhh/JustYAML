"""End-to-end pure-Python loader comparison on identical input."""
import statistics
import timeit

import yaml
from ruamel.yaml import YAML

import justyaml

reference = YAML(typ="safe", pure=True)
text = "services:\n" + "".join(
    f"  - name: worker-{i}\n    port: {8000 + i}\n    active: true\n"
    "    labels: [batch, public]\n" for i in range(50)
)
expected = yaml.load(text, Loader=yaml.SafeLoader)
for label, func in [
    ("JustYAML", lambda: justyaml.load(text)),
    ("PyYAML SafeLoader", lambda: yaml.load(text, Loader=yaml.SafeLoader)),
    ("ruamel.yaml safe pure", lambda: reference.load(text)),
]:
    assert func() == expected
    timings = timeit.repeat(func, number=5, repeat=7)
    print(f"{label} bytes={len(text.encode())} median_ms={statistics.median(timings)*200:.3f} "
          f"best_ms={min(timings)*200:.3f} repeats={len(timings)} batch=5")
