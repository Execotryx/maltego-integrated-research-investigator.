"""Shared serialization and validation for untrusted graph data and proposals."""
import hashlib
import json
import re
from pathlib import Path

SKILL = "cognitive-research:research-investigator"
KINDS = ("finding", "hypothesis", "contradiction", "test", "conclusion", "uncertainty")
MAX_ITEMS = 12
MAX_FILE = 8 * 1024 * 1024
MAX_SNAPSHOT = 96 * 1024
MAX_PROPOSAL = 32 * 1024
MARKER = "[MR:"


class Invalid(ValueError):
    """Expected input or workflow error suitable for display to the operator."""


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(encode(value).encode()).hexdigest()


def decode(raw):
    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise Invalid("Duplicate JSON key.")
        return obj

    def reject_number(_):
        raise Invalid("Non-finite JSON number.")

    try:
        return json.loads(raw, object_pairs_hook=unique, parse_constant=reject_number)
    except (ValueError, RecursionError, UnicodeError) as exc:
        raise Invalid("Malformed or ambiguous JSON.") from exc


def read_text(path, limit=MAX_FILE):
    with Path(path).open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise Invalid(f"Input exceeds {limit} bytes. Export a smaller selection.")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeError as exc:
        raise Invalid("Expected UTF-8 input.") from exc


def line(value, field, limit=240):
    if not isinstance(value, str) or not value.strip() or len(value) > limit or not value.isprintable():
        raise Invalid(f"{field} needs 1 to {limit} printable characters on one line.")
    return value.strip()


def case_key(key):
    if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,47}", key):
        raise Invalid("Case ID must start with a letter or digit and use 1–48 letters, digits, _ or -.")
    return key


def schema(snapshot):
    """Keep the CLI contract in the common subset of structured output schemas."""
    def obj(props):
        return {"type": "object", "properties": props, "required": list(props),
                "additionalProperties": False}

    def array(item):
        return {"type": "array", "items": item}

    string = {"type": "string"}
    return obj({
        "case_id": {**string, "enum": [snapshot["case_id"]]},
        "snapshot": {**string, "enum": [digest(snapshot)]},
        "methods": array(string),
        "items": array(obj({
            "kind": {**string, "enum": list(KINDS)},
            "text": string,
            "evidence_ids": array(string),
        })),
    })


def validate(snapshot, proposal):
    """Validate independently of any model provider or JSON schema implementation."""
    if type(proposal) is not dict or set(proposal) != {"case_id", "snapshot", "methods", "items"}:
        raise Invalid("Unexpected proposal fields.")
    if proposal["case_id"] != snapshot["case_id"] or proposal["snapshot"] != digest(snapshot):
        raise Invalid("Proposal refers to a different case or evidence snapshot.")
    methods = proposal["methods"]
    if not isinstance(methods, list) or not 1 <= len(methods) <= 10 or any(
        not isinstance(m, str) or not re.fullmatch(r"[a-z][a-z0-9-]{0,63}", m) for m in methods
    ) or len(set(methods)) != len(methods):
        raise Invalid("List 1–10 distinct method names in lowercase with hyphens.")
    items = proposal["items"]
    if not isinstance(items, list) or not 1 <= len(items) <= MAX_ITEMS:
        raise Invalid(f"Supply 1–{MAX_ITEMS} review items.")
    known = {x["id"] for x in snapshot["entities"] + snapshot["links"]}
    seen = set()
    for item in items:
        if type(item) is not dict or set(item) != {"kind", "text", "evidence_ids"} or item["kind"] not in KINDS:
            raise Invalid("Unknown item type or fields.")
        text = line(item["text"], "Item")
        if text != item["text"] or "<" in text or ">" in text or MARKER.casefold() in text.casefold():
            raise Invalid("Review items require plain text without markup or reserved prefixes.")
        if text.casefold() in seen:
            raise Invalid("Duplicate review text.")
        seen.add(text.casefold())
        refs = item["evidence_ids"]
        if not isinstance(refs, list) or not 1 <= len(refs) <= 16 or any(
            not isinstance(ref, str) or ref not in known for ref in refs
        ) or len(set(refs)) != len(refs):
            raise Invalid("Every item must cite 1–16 distinct entity or link IDs from this snapshot.")
    if len(encode(proposal).encode()) > MAX_PROPOSAL:
        raise Invalid("Proposal is too large.")
    return proposal
