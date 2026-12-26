"""Optional Maltego Transforms SDK integration for a Desktop selection."""
from pathlib import Path

from .ingest import normalize
from .model import Invalid, digest, case_key, line
from .output import graph_rows
from .store import database


def selection(graph):
    """Use a stable order across repeated selections of the same Desktop graph."""
    nodes = [{"id": n.maltego_entity_id, "type": n.TYPE_NAME, "value": n.value}
             for n in graph.entities]
    links = [{"id": e.maltego_link_id, "sourceId": e.source_id, "targetId": e.target_id,
              "isReversed": e.is_reversed, "label": e.label} for e in graph.links]
    return {"entities": sorted(nodes, key=lambda x: x["id"]),
            "links": sorted(links, key=lambda x: x["id"])}


def reviewed_rows(db, case, question, raw):
    snapshot, mapping = normalize(case, question, raw)
    if db.case(case)["fingerprint"] != digest([snapshot, mapping]):
        raise Invalid("Selection changed. Re-select the original inputs or open a new case.")
    rows = list(graph_rows(*db.approved(case)))
    if len({v for left, right, _ in rows for v in (left, right)}) > 24:
        raise Invalid("Review exceeds the Desktop result budget. Use CSV export.")
    return rows


def register(path, case, question):
    """Bind this server instance to one operator-selected case. No model is called."""
    from maltego.server import MaltegoGraph, MaltegoEntity, register_transform

    Phrase = MaltegoEntity["maltego.Phrase"]

    path = Path(path).resolve()
    case_key(case)
    line(question, "Question", 1000)

    @register_transform(display_name="Capture selection [Research]")
    async def capture_selection(graph: MaltegoGraph) -> Phrase:
        with database(path, create=True) as db:
            db.add(case, question, selection(graph))
        return Phrase(case)

    @register_transform(display_name="Show approved review [Research]")
    async def show_approved_review(graph: MaltegoGraph) -> MaltegoGraph:
        with database(path, readonly=True) as db:
            rows = reviewed_rows(db, case, question, selection(graph))
        out = MaltegoGraph()
        nodes = {}
        for left, right, label in rows:
            for value in (left, right):
                if value not in nodes:
                    nodes[value] = out.add_entity(Phrase(value))
            out.add_link(nodes[left], nodes[right], label=label)
        return out

    return capture_selection, show_approved_review


def serve(path, case, question, port, cert=None, key=None):
    """Start the optional SDK server on loopback only."""
    from maltego.server import MaltegoServerSettings, ServerHTTPSettings, run_server

    if bool(cert) != bool(key):
        raise Invalid("Provide both a trusted certificate and private key for HTTPS.")
    register(path, case, question)
    settings = MaltegoServerSettings(
        server_name="Maltego Research", ns="execotryx.research", author="Execotryx",
        http_settings=ServerHTTPSettings(
            protocol="https" if cert else "http", http_addr="127.0.0.1",
            http_port=port, cors_allowed_origins=[],
            **({"cert_file": cert, "cert_key": key} if cert else {}),
        ),
    )
    if settings.http_settings.http_addr != "127.0.0.1":
        raise Invalid("The example server must run on loopback.")
    run_server(settings=settings)
