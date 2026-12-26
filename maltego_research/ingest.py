"""Import selected values only. Keep original identifiers out of the model payload."""
import csv
import io
import math
from pathlib import Path

from .model import Invalid, MARKER, MAX_SNAPSHOT, case_key, decode, encode, line, read_text


def _scalar(value, name, limit=320):
    if type(value) is int or (type(value) is float and math.isfinite(value)):
        value = str(value)
    return line(value, name, limit)


def _properties(row):
    props = row.get("properties", [])
    if isinstance(props, dict):
        return props
    if not isinstance(props, list) or any(
        not isinstance(p, dict) or not isinstance(p.get("name"), str) for p in props
    ):
        raise Invalid("Invalid property collection.")
    result = {p["name"]: p.get("value") for p in props}
    if len(result) != len(props):
        raise Invalid("Ambiguous property names.")
    return result


def _pick(row, *keys, default=None):
    for key in keys:
        if key in row and row[key] is not None and row[key] != "":
            return row[key]
    return default


def _columns(headers, row):
    names = [name.strip().lower() for name in headers]
    nonempty = [name for name in names if name]
    if len(set(nonempty)) != len(nonempty):
        raise Invalid("Duplicate CSV column.")
    if any(v.strip() for v in row[len(names):]):
        raise Invalid("Unexpected extra CSV values.")
    return {name: v.strip() for name, v in zip(names, row) if name}


def _csv(graph, raw, value_field, links_only=False):
    """Read Maltego grouped or flat properties, separate links, or a two-value table."""
    headers, display, mode, entity_type = [], [], "", ""
    edge_values = {}
    try:
        header = raw.lstrip().split("\n", 1)[0]
        delimiter = ";" if header.count(";") > header.count(",") else ","
        rows = list(csv.reader(io.StringIO(raw, newline=""), delimiter=delimiter, strict=True))
    except csv.Error as exc:
        raise Invalid("Invalid CSV quoting or field size.") from exc

    for index, row in enumerate(rows):
        if not any(v.strip() for v in row):
            continue
        first = row[0].strip().lower()
        following = rows[index + 1] if index + 1 < len(rows) else []
        if (following and following[0].strip().lower() in {"entityid", "linkid"}
                and first not in {"entityid", "linkid"}):
            display = row
            continue
        if first in {"entityid", "linkid"} or (not headers and first in {
            "source", "source entity", "sourceentityid", "sourceid", "source_id", "id"
        }):
            headers = row
            cols = {h.strip().lower() for h in row}
            if "entityid" in cols or ("id" in cols and "target" not in cols):
                mode = "entity"
                entity_type = display[0].strip() if display else ""
            elif cols.intersection({"sourceentityid", "sourceid", "source_id"}) or links_only or "linkid" in cols:
                mode = "link"
            elif {"source", "target"} <= cols or {"source entity", "target entity"} <= cols:
                mode = "pairs"
            else:
                raise Invalid("Unrecognized table header.")
            if links_only and mode != "link":
                raise Invalid("Expected a separate link table.")
            display = []
            continue
        if not mode:
            raise Invalid("Unrecognized CSV. Use a Maltego entity table or source,target columns.")
        fields = _columns(headers, row)
        if mode == "entity":
            typ = _pick(fields, "entitytype", "type", default=entity_type or "maltego.Phrase")
            field = (value_field or "").lower()
            value = fields.get(field) if field else _pick(
                fields, "value", "entityvalue", "text", "phrase", "name", "title", "fqdn"
            )
            if not field and not value and entity_type and len(row) > 1:
                value = row[1]
            if not value:
                raise Invalid(f"No entity value on CSV line {index+1}. Select --value-field or use a value table.")
            graph["entities"].append({
                "id": _pick(fields, "entityid", "id"), "type": typ, "value": value,
                "origin": fields.get("origin"), "observed_at": fields.get("observed_at"),
            })
        else:
            left = _pick(fields, "sourceentityid", "sourceid", "source_id", "source", "source entity")
            right = _pick(fields, "targetentityid", "targetid", "target_id", "target", "target entity")
            if mode == "pairs":
                for value in (left, right):
                    if value not in edge_values:
                        key = f"row-{len(edge_values)+1}"
                        edge_values[value] = key
                        graph["entities"].append({"id": key, "value": value})
                left, right = edge_values[left], edge_values[right]
            reverse = fields.get("maltego.link.is_reversed", "").lower()
            if reverse not in {"", "true", "false", "0", "1"}:
                raise Invalid("Unrecognized link direction.")
            graph["links"].append({
                "isReversed": reverse in {"true", "1"},
                "id": _pick(fields, "linkid", "id"), "source": left, "target": right,
                "label": _pick(fields, "maltego.link.label", "label", "relation", "maltego.link.transform.display-name"),
                "origin": fields.get("origin"),
                "observed_at": _pick(fields, "observed_at", "maltego.link.transform.run-date"),
            })


def read_graph(path, links=None, value_field=None):
    """Parse CSV exports or a JSON selection, including an SDK v3 input.graph envelope."""
    content = read_text(path)
    if Path(path).suffix.lower() == ".csv":
        graph = {"entities": [], "links": []}
        _csv(graph, content, value_field)
        if links:
            _csv(graph, read_text(links), None, links_only=True)
        return graph
    if links or value_field:
        raise Invalid("--links and --value-field apply to CSV only.")
    graph = decode(content)
    for wrapper in ("input", "graph"):
        if isinstance(graph, dict) and wrapper in graph:
            graph = graph[wrapper]
    return graph


def _evidence(value, name, limit=320):
    text = _scalar(value, name, limit)
    if MARKER.lower() in text.lower():
        raise Invalid("Generated review material cannot be imported as fresh evidence.")
    return text


def _context(row):
    return {key: _evidence(row[key], key, 160) for key in ("origin", "observed_at")
            if row.get(key) is not None and row[key] != ""}


def normalize(case, question, graph):
    """Return a bounded evidence snapshot plus a local-only ID map."""
    if not isinstance(graph, dict) or not isinstance(graph.get("entities"), list) or not isinstance(
        graph.get("links"), list
    ):
        raise Invalid("Expected entities and links arrays. Unsupported graph layout.")
    if not 1 <= len(graph["entities"]) <= 400 or len(graph["links"]) > 800:
        raise Invalid("Select 1–400 entities and at most 800 links.")
    snapshot = {"case_id": case_key(case), "question": line(question, "Question", 1000),
                "entities": [], "links": []}
    by_id, original, links = {}, {}, set()
    for i, row in enumerate(graph["entities"], 1):
        if not isinstance(row, dict):
            raise Invalid("Malformed entity.")
        source_id = _scalar(row.get("id"), "Entity ID")
        if source_id in by_id:
            raise Invalid("Duplicate entity ID.")
        eid = f"E{i}"
        by_id[source_id], original[eid] = eid, source_id
        value = row.get("value")
        if value is None and isinstance(row.get("valueRef"), str):
            value = _properties(row).get(row["valueRef"])
        snapshot["entities"].append({
            "id": eid, "type": _evidence(row.get("type", "maltego.Phrase"), "Type", 100),
            "value": _evidence(value, "Entity value"), **_context(row),
        })
    for i, row in enumerate(graph["links"], 1):
        if not isinstance(row, dict):
            raise Invalid("Malformed link.")
        key = f"L{i}"
        props = _properties(row)
        if row.get("id") is not None:
            lid = _scalar(row["id"], "Link ID")
            if lid in links:
                raise Invalid("Duplicate link ID.")
            original[key] = lid
            links.add(lid)
        left = _scalar(_pick(row, "sourceId", "source"), "Source")
        right = _scalar(_pick(row, "targetId", "target"), "Target")
        if left not in by_id or right not in by_id:
            raise Invalid("A link references an entity outside this snapshot.")
        reverse = row.get("isReversed", props.get("maltego.link.is_reversed", False))
        if type(reverse) is not bool:
            raise Invalid("Invalid link direction.")
        if reverse:
            left, right = right, left
        label = _pick(row, "label", "relation", default=props.get("maltego.link.label") or "linked to")
        link = {"id": key, "source": by_id[left], "target": by_id[right],
                "label": _evidence(label, "Link label", 160), **_context(row)}
        if "observed_at" not in link and props.get("maltego.link.transform.run-date"):
            link["observed_at"] = _evidence(props["maltego.link.transform.run-date"], "Run date", 160)
        snapshot["links"].append(link)
    if len(encode(snapshot).encode()) > MAX_SNAPSHOT:
        raise Invalid("Snapshot exceeds 96 KiB. Select a smaller subgraph.")
    return snapshot, original
