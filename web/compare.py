"""Bounded conversions for the browser worker. No application constructors."""

import base64
import datetime as _datetime
import json
import math
import re
from itertools import zip_longest

import justyaml
from justyaml.scanner import decode, encoding

MISSING = object()
KEY = object()
KINDS = {
    bool: "boolean",
    int: "number",
    float: "number",
    str: "string",
    list: "array",
    dict: "object",
    type(None): "null",
}


class TypedText(str):
    """JSON-compatible text that retains the source scalar's semantic type."""

    def __new__(cls, value, value_kind):
        result = str.__new__(cls, value)
        result.value_kind = value_kind
        return result


class Projection:
    """A fresh output budget and recursion stack for each parser result."""

    def __init__(self):
        self.remaining = 12000
        self.chars = 500000
        self.active = set()

    def charge(self, text):
        self.chars -= len(text)
        if self.chars < 0:
            raise ValueError("Result too large for the playground")
        return text

    def mapping(self, obj, depth):
        result = {}
        pairs = obj.items() if isinstance(obj, dict) else obj
        for key, item in pairs:
            key = self.walk(key, depth + 1)
            if not isinstance(key, str):
                key = self.charge(json.dumps(key, ensure_ascii=False))
            if key in result:
                raise ValueError("Keys collide in JSON")
            result[key] = self.walk(item, depth + 1)
        # A frozen mapping key has no insertion order. Sort after projection,
        # when all keys have the same type and collisions have been checked.
        return dict(sorted(result.items())) if isinstance(obj, frozenset) else result

    def walk(self, obj, depth=0):
        self.remaining -= 1
        if self.remaining < 0 or depth > 60:
            raise ValueError("Result too large for the playground")
        if type(obj) is str:
            return self.charge(obj)
        if isinstance(obj, (dict, list, tuple, frozenset)):
            owner = id(obj)
            if owner in self.active:
                raise ValueError("Recursive alias")
            self.active.add(owner)
            if isinstance(obj, (list, tuple)):
                result = [self.walk(x, depth + 1) for x in obj]
            else:
                result = self.mapping(obj, depth)
            self.active.remove(owner)
            return result
        return self.scalar(obj)

    def scalar(self, obj):
        if isinstance(obj, float) and not math.isfinite(obj):
            return str(obj)
        if isinstance(obj, _datetime.datetime):
            return TypedText(self.charge(obj.isoformat()), "datetime")
        if isinstance(obj, _datetime.date):
            return TypedText(self.charge(obj.isoformat()), "date")
        if isinstance(obj, bytes):
            return TypedText(self.charge(base64.b64encode(obj).decode("ascii")), "bytes")
        if isinstance(obj, (int, float, type(None))):
            return obj
        return self.charge(str(obj))


def as_json(value):
    return Projection().walk(value)


def kind(value):
    if isinstance(value, TypedText):
        return value.value_kind
    return KINDS[type(value)]


def typed_keys(left, right, path):
    # JSON object keys are strings. A union of the projected mappings would
    # hide a PyYAML date or binary key with exactly the same visible spelling.
    for key in right:
        if isinstance(key, TypedText) and key in left:
            yield path + (key, KEY), str(key), key


def differences(left, right, path=()):
    if isinstance(left, dict) and isinstance(right, dict):
        yield from typed_keys(left, right, path)
        for key in left | right:
            yield from differences(left.get(key, MISSING), right.get(key, MISSING), path + (key,))
    elif isinstance(left, list) and isinstance(right, list):
        for index, (a, b) in enumerate(zip_longest(left, right, fillvalue=MISSING)):
            yield from differences(a, b, path + (index,))
    elif left is MISSING or right is MISSING or kind(left) != kind(right) or left != right:
        yield path, left, right


def label(path):
    if path and path[-1] is KEY:
        return label(path[:-1]) + " (key)"
    result = ""
    for key in path:
        if isinstance(key, str) and re.fullmatch(r"[A-Za-z_][\w-]*", key):
            result += ("." if result else "") + key
        else:
            result += "[" + json.dumps(key, ensure_ascii=False) + "]"
    return result or "$"


def cell(value):
    if value is MISSING:
        return None
    text = json.dumps(value, ensure_ascii=False)
    if len(text) <= 120:
        return [text, kind(value)]
    # Keep the table small. The detail dialog and export can show a longer
    # representation while retaining a fixed upper bound per row.
    return [text[:120] + "…", kind(value), text[:4096], len(text) > 4096]


def leaves(value, path=()):
    """Visit scalar positions in the same order as the JSON encoder."""
    if isinstance(value, (dict, list)):
        items = value.items() if isinstance(value, dict) else enumerate(value)
        for key, child in items:
            yield from leaves(child, path + (key,))
    else:
        yield path


def key_paths(value, path=()):
    if isinstance(value, dict):
        for key, child in value.items():
            yield path + (key, KEY)
            yield from key_paths(child, path + (key,))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from key_paths(child, path + (index,))


def present(response):
    # Send JSON text to the browser so JavaScript never rounds integer identifiers.
    changed = set()
    rows = []
    if "justyaml" in response and "pyyaml" in response:
        for path, a, b in differences(response["justyaml"], response["pyyaml"]):
            changed.add(path)
            if len(rows) < 100:
                rows.append([label(path), cell(a), cell(b)])
    response.update(rows=rows, count=len(changed))
    return encode_results(response, changed)


def encode_results(response, changed):
    mark_keys = any(path and path[-1] is KEY for path in changed)
    for key in ("justyaml", "pyyaml"):
        if key in response:
            value = response[key]
            response[key] = json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False)
            response[key + "Marks"] = [
                index for index, path in enumerate(leaves(value)) if path in changed
            ]
            if mark_keys:
                response[key + "KeyMarks"] = [
                    index for index, path in enumerate(key_paths(value)) if path in changed
                ]
    return json.dumps(response)


def quote_preview(tree):
    """Use the library's source edits even for keys that disappear in JSON."""
    try:
        count = tree.quote_legacy_booleans()
    except justyaml.YAMLError as exc:
        return {"error": str(exc)}
    if count:
        return {"count": count, "text": tree.render()}
    return None


def compare(text):
    response = {}
    try:
        tree = justyaml.parse(text)
        response["events"] = "\n".join(justyaml.events(tree))
        result = justyaml.load_all(tree, max_nodes=12000, preserve_floats=True)
        response["findings"] = [
            [w.line, w.column, w.value, w.legacy_boolean] for w in justyaml.audit(tree)
        ]
        response["justyaml"] = as_json(result[0] if len(result) == 1 else result)
        response["quote"] = quote_preview(tree)
    except (ValueError, OverflowError, RecursionError) as exc:
        response["leftError"] = str(exc)
        response.setdefault("events", str(exc))
        if isinstance(exc, justyaml.YAMLError):
            response["errorPosition"] = [exc.line, exc.column]
        if isinstance(exc, justyaml.LimitError):
            response["rightError"] = "Stopped at the playground resource limit"
    if "rightError" not in response:
        compare_reference(text, response)
    return present(response)


def compare_reference(text, response):
    import yaml

    try:
        result = list(yaml.safe_load_all(text))
        response["pyyaml"] = as_json(result[0] if len(result) == 1 else result)
    except (yaml.YAMLError, TypeError, ValueError, RecursionError, OverflowError) as exc:
        response["rightError"] = str(exc)[:1000]


def compare_file(encoded):
    """Keep file bytes separate from the textarea's mandatory LF normalization."""
    raw = base64.b64decode(encoded, validate=True)
    try:
        text = decode(raw)
    except justyaml.YAMLError as exc:
        return json.dumps({"fileError": str(exc)})
    displayed = text.replace("\r\n", "\n").replace("\r", "\n")
    if len(displayed.encode("utf-16-le")) > 65536 * 2:
        return json.dumps({"fileError": "File exceeds the editor limit of 65,536 UTF-16 units."})
    codec = encoding(raw)
    result = json.loads(compare(text))
    result.update(fileText=displayed, codec=codec)
    quote = result.get("quote")
    if quote and "text" in quote:
        quoted = quote["text"]
        quote["encoded"] = base64.b64encode(quoted.encode(codec)).decode("ascii")
        quote["text"] = quoted.replace("\r\n", "\n").replace("\r", "\n")
    return json.dumps(result)
