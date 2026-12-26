"""Review graphs use visibly distinct Phrase values and never overwrite source entities."""
import csv
import io
from xml.etree import ElementTree as ET

from .model import MARKER, MAX_ITEMS, Invalid


def labels(snapshot, review):
    case = snapshot["case_id"]
    result = []
    for i, item in enumerate(review["body"]["items"], 1):
        refs = ", ".join(item["evidence_ids"])
        result.append(f"{MARKER}{case}:R{i}] {item['kind'].title()} ({refs}) | {item['text']}")
    return result


def graph_rows(snapshot, review):
    """Preserve edges and explicitly represent any link cited as evidence."""
    root = snapshot["case_id"]
    entities = {}
    for node in snapshot["entities"]:
        key = node["id"]
        name = f"{MARKER}{root}:{key}] {node['type']} | {node['value']}"
        entities[key] = name
        yield root, name, "input entity"
    items = review["body"]["items"]
    cited = {ref for item in items for ref in item["evidence_ids"]}
    for edge in snapshot["links"]:
        left, right = entities[edge["source"]], entities[edge["target"]]
        key = edge["id"]
        yield left, right, f"{key} | {edge['label']}"
        if key in cited:
            label = f"{MARKER}{root}:{key}] {edge['label']}"
            entities[key] = label
            yield left, label, "link source"
            yield label, right, "link target"
    for label, item in zip(labels(snapshot, review), items):
        yield root, label, "reviewed " + item["kind"]
        for ref in item["evidence_ids"]:
            yield entities[ref], label, "cited by"


def table(snapshot, review):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(("source", "target", "relation"))
    writer.writerows(graph_rows(snapshot, review))
    return stream.getvalue().encode("utf-8-sig")


def xml(message, entries=()):
    if len(entries) > MAX_ITEMS:
        raise Invalid("Too many results for this Transform.")
    root = ET.Element("MaltegoMessage")
    response = ET.SubElement(root, "MaltegoTransformResponseMessage")
    entities = ET.SubElement(response, "Entities")
    for value, relation in entries:
        node = ET.SubElement(entities, "Entity", Type="maltego.Phrase")
        ET.SubElement(node, "Value").text = value
        ET.SubElement(node, "Weight").text = "100"
        fields = ET.SubElement(node, "AdditionalFields")
        ET.SubElement(fields, "Field", Name="link#maltego.link.label",
                      DisplayName="Label", MatchingRule="loose").text = relation
    messages = ET.SubElement(response, "UIMessages")
    ET.SubElement(messages, "UIMessage", MessageType="Inform").text = message
    return ET.tostring(root, encoding="utf-8")


def local_review(snapshot, review):
    entries = [(name, "reviewed " + item["kind"])
               for name, item in zip(labels(snapshot, review), review["body"]["items"])]
    return xml(f"Approved review {review['token'][:12]}. Import CSV for all evidence links.", entries)
