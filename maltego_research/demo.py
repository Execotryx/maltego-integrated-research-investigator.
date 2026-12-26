"""Synthetic two-observation example. No external data or inference."""

GRAPH = {
    "entities": [
        {"id": "off", "value": "Caching off and batching off, 8 s", "origin": "synthetic A"},
        {"id": "on", "value": "Caching on and batching on, 4 s", "origin": "synthetic B"},
    ],
    "links": [{"id": "pair", "source": "off", "target": "on", "label": "same benchmark"}],
}
QUESTION = "Which optimization explains the observed change, and how could we tell?"


def sample(snapshot):
    from .model import digest
    return {
        "case_id": snapshot["case_id"], "snapshot": digest(snapshot),
        "methods": ["strong-inference"],
        "items": [
            {"kind": "finding", "text": "The combined run took half as long.",
             "evidence_ids": ["E1", "E2"]},
            {"kind": "hypothesis", "text": "Caching alone could explain the change.",
             "evidence_ids": ["E1", "E2"]},
            {"kind": "hypothesis", "text": "Batching alone could explain the change.",
             "evidence_ids": ["E1", "E2"]},
            {"kind": "hypothesis", "text": "Both features may be necessary.",
             "evidence_ids": ["E1", "E2"]},
            {"kind": "test", "text": "Repeat all four combinations in randomized order under matched conditions.",
             "evidence_ids": ["L1"]},
            {"kind": "conclusion", "text": "The observations leave individual contributions unresolved.",
             "evidence_ids": ["E1", "E2"]},
        ],
    }
