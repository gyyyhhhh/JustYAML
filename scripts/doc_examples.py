"""Collect all executable Python examples from this checkout's documentation."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def documentation_examples():
    examples = []
    for path, count in (("docs/TRADE_OFFS.md", 13), ("README.md", 3)):
        document = (ROOT / path).read_text(encoding="utf-8")
        blocks = re.findall(r"^```python\n(.*?)^```$", document, re.DOTALL | re.MULTILINE)
        assert len(blocks) == count, (path, len(blocks), count)
        examples.extend(blocks)
    return examples
