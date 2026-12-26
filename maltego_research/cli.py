"""Operator commands. All machine-readable output goes to stdout."""
import argparse
import json
from pathlib import Path
import sqlite3
import sys
import tempfile

from . import __version__, codex, demo
from .ingest import read_graph
from .model import Invalid, MAX_PROPOSAL, decode, digest, read_text, schema
from .output import table
from .store import database


def parser():
    cli = argparse.ArgumentParser(prog="maltego-research", description=__doc__)
    cli.add_argument("--version", action="version", version=__version__)
    cli.add_argument("--db", type=Path, default=Path(".mri/cases.sqlite3"),
                     help="local case database (default .mri/cases.sqlite3)")
    commands = cli.add_subparsers(dest="action", required=True)

    def case(name, help_text):
        command = commands.add_parser(name, help=help_text)
        command.add_argument("case", help="immutable case identifier")
        return command

    commands.add_parser("doctor", help="verify local Codex plugin discovery without a model turn")
    commands.add_parser("demo", help="stage the offline CACHE8 fixture for inspection")
    load = case("import", "create a case from CSV or graph JSON")
    load.add_argument("input", type=Path)
    load.add_argument("--links", type=Path, help="separate Maltego link table")
    load.add_argument("--value-field", help="property column to use for CSV entity values")
    load.add_argument("--question", required=True)
    case("show", "inspect evidence, local IDs, proposals and review tokens")
    case("schema", "show the proposal schema for this snapshot")
    case("packet", "preview the exact evidence and digest passed to Codex")
    run = case("run", "send this snapshot to the local Codex CLI and stage a proposal")
    run.add_argument("--allow-model", action="store_true", required=True,
                     help="allow the configured provider to process the snapshot")
    run.add_argument("--method", help="explicitly load an enabled method, e.g. strong-inference")
    run.add_argument("--timeout", type=int, default=180)
    case("stage", "validate and stage a proposal from a JSON file").add_argument("input", type=Path)
    for action in ("approve", "reject"):
        decision = case(action, f"{action} one pending proposal by its entire token")
        decision.add_argument("token")
        decision.add_argument("--by", required=True, help="local reviewer label")
        decision.add_argument("--note")
    case("export", "create a new Maltego CSV for an approved review").add_argument("output", type=Path)
    case("mcp", "serve the named case via stdio (requires the mcp extra)")
    sdk = case("sdk", "run selection Transforms on loopback (requires the sdk extra)")
    sdk.add_argument("--question", required=True)
    sdk.add_argument("--port", type=int, default=3000)
    sdk.add_argument("--cert")
    sdk.add_argument("--key")
    return cli


def execute(args):
    action = args.action
    if action == "doctor":
        with tempfile.TemporaryDirectory() as tmp:
            return codex.discover(codex.executable(), Path(tmp).resolve())
    if action == "mcp":
        from .mcp_server import server_for
        server_for(args.db, args.case).run(transport="stdio")
        return
    if action == "sdk":
        from .sdk import serve
        serve(args.db, args.case, args.question, args.port, args.cert, args.key)
        return
    case = "CACHE8" if action == "demo" else args.case
    readonly = action in {"show", "export", "schema", "packet"}
    with database(args.db, create=action in {"demo", "import"}, readonly=readonly) as db:
        if action == "import":
            graph = read_graph(args.input, args.links, args.value_field)
            snapshot = db.add(case, args.question, graph)
            return {"case_id": case, "snapshot": digest(snapshot),
                    "entities": len(snapshot["entities"]), "links": len(snapshot["links"])}
        if action == "show":
            return db.inspect(case)
        if action == "packet":
            return codex.packet(db.snapshot(case))
        if action == "schema":
            return schema(db.snapshot(case))
        if action == "export":
            evidence, review = db.approved(case)
            data = table(evidence, review)
            with args.output.open("xb") as file:
                file.write(data)
            return {"file": str(args.output), "token": review["token"]}
        if action in {"approve", "reject"}:
            db.decide(case, args.token, action == "approve", args.by, args.note)
            return {"case_id": case, "token": args.token,
                    "state": "approved" if action == "approve" else "rejected"}
        if action == "demo":
            snapshot = db.add(case, demo.QUESTION, demo.GRAPH)
            token = db.stage(case, demo.sample(snapshot), {"channel": "synthetic"})
        elif action == "stage":
            token = db.stage(case, decode(read_text(args.input, MAX_PROPOSAL)), {"channel": "file"})
        elif action == "run":
            token = codex.run_case(db, case, args.timeout, args.method)
        else:
            raise Invalid("Unknown action.")
        return {"case_id": case, "state": "pending", "token": token}


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        result = execute(args)
        if result is not None:
            print(json.dumps(result, indent=2, ensure_ascii=not sys.stdout.isatty()))
    except ImportError as exc:
        print(f"Missing dependency {exc.name}. Install the matching optional extra.", file=sys.stderr)
        return 2
    except (Invalid, OSError, sqlite3.Error) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    return 0
