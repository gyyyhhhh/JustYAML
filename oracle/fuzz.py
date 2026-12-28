"""Reproducible shards, in-process per-case timer and out-of-process watchdog."""
import multiprocessing as mp
import os
import random
import sys
import time
from queue import Empty

import justyaml
from fixtures import verified

TOTAL = 3_000_000
SEED = 697761
CHARS = b"abcde01239 \t\n\r\t\n \n  \"'\x00.-+!:[]{},#*&%?\\>|`~@"


def generate(rng, i, samples):
    width = rng.randrange(1, 100)
    mode = i % 5
    if mode == 0:
        return rng.randbytes(width)
    if mode == 1:
        return bytes(rng.choices(CHARS, k=width))
    if mode == 2:
        return rng.choice([b"[", b"{", b"- "]) * rng.randrange(1, 155) + rng.randbytes(4).hex().encode()
    source = rng.choice(samples)
    cut = rng.randrange(len(source) + 1)
    noise = bytes(rng.choices(CHARS, k=width % 11 + 1))
    if mode == 3:
        return source[:cut] + noise + source[cut + rng.randrange(9):]
    return b"key: " + noise + b"\n - " + source[:cut]


def worker(index, count, samples, messages):
    rng = random.Random(SEED + index)
    peak = accepted = 0
    for i in range(count):
        data = generate(rng, i, samples)
        t = time.perf_counter()
        try:
            justyaml.load_all(data)
            accepted += 1
        except justyaml.YAMLError:
            pass
        except BaseException:
            print("failure", index, i, repr(data), file=sys.stderr, flush=True)
            raise
        elapsed = time.perf_counter() - t
        if elapsed > 1:
            raise TimeoutError((index, i, elapsed, data))
        peak = max(elapsed, peak)
        if i % 1000 == 0:
            messages.put((index, i, None))
    messages.put((index, count, (accepted, peak)))


def main():
    samples = [v for k, v in verified("suite").items() if k.endswith("/in.yaml")]
    workers = min(8, os.cpu_count() or 1)
    messages = mp.Queue()
    procs = []
    reported = {}
    progress = [0] * workers
    updated = [time.monotonic()] * workers
    try:
        for idx in range(workers):
            n = TOTAL // workers + (idx < TOTAL % workers)
            p = mp.Process(target=worker, args=(idx, n, samples, messages))
            p.start()
            procs.append(p)
        mark = 0
        while len(reported) < workers:
            try:
                idx, i, result = messages.get(timeout=0.5)
                progress[idx] = i
                updated[idx] = time.monotonic()
                if result is not None:
                    reported[idx] = result
                if sum(progress) >= mark + 500_000:
                    mark += 500_000
                    print("iterations", mark, flush=True)
            except Empty:
                pass
            for idx, p in enumerate(procs):
                if p.exitcode not in (None, 0):
                    raise RuntimeError((idx, p.exitcode))
                if idx not in reported and time.monotonic() - updated[idx] > 30:
                    raise TimeoutError(("stalled shard", idx, progress[idx]))
        for p in procs:
            p.join(10)
            assert p.exitcode == 0
        assert sum(progress) == TOTAL
        print(f"seed={SEED} shards={workers} iterations={sum(progress)} "
              f"accepted={sum(x[0] for x in reported.values())} "
              f"max_ms={max(x[1] for x in reported.values())*1000:.3f} "
              "unhandled=0 crashes=0 hangs=0")
    finally:
        for p in procs:
            if p.is_alive():
                p.terminate()
                p.join()


if __name__ == "__main__":
    main()
