from time import perf_counter_ns

import justyaml

doc = 'root: &a ["leaf"]\n'
for source, dest in zip("abcdefghij", "bcdefghijk"):
    doc += f"level_{dest}: &{dest} [" + ", ".join(["*" + source] * 10) + "]\n"

times = []
for attempt in range(10):
    start = perf_counter_ns()
    try:
        justyaml.load(doc)
    except justyaml.LimitError:
        times.append(perf_counter_ns() - start)
    else:
        raise AssertionError("alias expansion accepted")
print(f"Billion Laughs rejected={len(times)} worst_ms={max(times)/1e6:.4f} limit_ms=5")
assert max(times) < 5_000_000
