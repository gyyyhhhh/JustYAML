"""Bounded conversions for the browser worker. No application constructors."""

import json
import math
import re
from itertools import zip_longest

import yaml

import justyaml

MISSING = object()


def as_json(value):
    remaining = 12000
    chars = 500000
    active = set()

    def walk(obj, depth):
        nonlocal remaining, chars
        remaining -= 1
        if remaining < 0 or depth > 60 or chars < 0:
            raise ValueError("Result too large for the playground")
        if isinstance(obj, (dict, list)):
            owner = id(obj)
            if owner in active:
                raise ValueError("Recursive alias")
            active.add(owner)
            if isinstance(obj, list):
                result = [walk(x, depth + 1) for x in obj]
            else:
                result = {}
                for key, item in obj.items():
                    if not isinstance(key, str):
                        key = json.dumps(walk(key, depth + 1), ensure_ascii=False)
                    if key in result:
                        raise ValueError("Keys collide in JSON")
                    chars -= len(key)
                    result[key] = walk(item, depth + 1)
            active.remove(owner)
            return result
        if isinstance(obj, float) and not math.isfinite(obj):
            return str(obj)
        if isinstance(obj, (int, float, type(None))):
            return obj
        chars -= len(str(obj))
        return str(obj)

    return walk(value, 0)


def kind(value):
    return {
        bool: "boolean",
        int: "number",
        float: "number",
        str: "string",
        list: "array",
        dict: "object",
        type(None): "null",
    }[type(value)]


def differences(left, right, path=()):
    if isinstance(left, dict) and isinstance(right, dict):
        for key in left | right:
            yield from differences(left.get(key, MISSING), right.get(key, MISSING), path + (key,))
    elif isinstance(left, list) and isinstance(right, list):
        for index, (a, b) in enumerate(zip_longest(left, right, fillvalue=MISSING)):
            yield from differences(a, b, path + (index,))
    elif left is MISSING or right is MISSING or kind(left) != kind(right) or left != right:
        yield path, left, right


def label(path):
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
    return [text if len(text) <= 120 else text[:120] + "…", kind(value)]


def leaves(value, path=()):
    """Visit scalar positions in the same order as the JSON encoder."""
    if isinstance(value, (dict, list)):
        items = value.items() if isinstance(value, dict) else enumerate(value)
        for key, child in items:
            yield from leaves(child, path + (key,))
    else:
        yield path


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
    for key in ("justyaml", "pyyaml"):
        if key in response:
            value = response[key]
            response[key] = json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False)
            response[key + "Marks"] = [
                index for index, path in enumerate(leaves(value)) if path in changed
            ]
    return json.dumps(response)


def quote_preview(text):
    """Use the library's source edits even for keys that disappear in JSON."""
    tree = justyaml.parse(text)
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
        response["events"] = "\n".join(justyaml.events(text))
        result = justyaml.load_all(text, max_nodes=12000, preserve_floats=True)
        response["justyaml"] = as_json(result[0] if len(result) == 1 else result)
        response["quote"] = quote_preview(text)
    except (ValueError, OverflowError, RecursionError) as exc:
        response["leftError"] = str(exc)
        response.setdefault("events", str(exc))
        if isinstance(exc, justyaml.LimitError):
            response["rightError"] = "Stopped at the playground resource limit"
    if "rightError" not in response:
        try:
            result = list(yaml.safe_load_all(text))
            response["pyyaml"] = as_json(result[0] if len(result) == 1 else result)
        except (yaml.YAMLError, TypeError, ValueError, RecursionError, OverflowError) as exc:
            response["rightError"] = str(exc)[:1000]
    return present(response)
