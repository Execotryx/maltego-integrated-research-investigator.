from importlib.util import find_spec
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from maltego_research import demo, sdk
from maltego_research.model import Invalid, digest
from maltego_research.store import database


class Console(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.db = self.root / "review.db"

    def cli(self, *args, fail=False):
        result = subprocess.run([sys.executable, "-m", "maltego_research", "--db", str(self.db), *args],
                                capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 2 if fail else 0, (args, result.stderr))
        if fail:
            self.assertFalse(result.stdout)
            self.assertNotIn(b"Traceback", result.stderr)
        else:
            return json.loads(result.stdout)

    def test_offline_demo(self):
        pending = self.cli("demo")
        self.cli("demo", fail=True)
        self.cli("export", "CACHE8", self.root / "early.csv", fail=True)
        self.assertFalse((self.root / "early.csv").exists())
        self.assertEqual(self.cli("show", "CACHE8")["proposals"][0]["token"], pending["token"])
        self.cli("approve", "CACHE8", pending["token"], "--by", "test")
        dest = self.root / "result.csv"
        self.cli("export", "CACHE8", dest)
        self.cli("export", "CACHE8", dest, fail=True)
        self.assertIn(b"cited by", dest.read_bytes())

    def test_review_from_file(self):
        path = self.root / "candidate.json"
        imported = self.cli("import", "M", "examples/benchmark.json", "--question", demo.QUESTION)
        schema = self.cli("schema", "M")
        packet = self.cli("packet", "M")
        self.assertEqual(packet.pop("snapshot"), imported["snapshot"])
        candidate = demo.sample(packet)
        self.assertEqual(schema["properties"]["snapshot"]["enum"], [candidate["snapshot"]])
        self.cli("run", "M", fail=True)
        path.write_text("{}", encoding="utf-8")
        self.cli("stage", "M", path, fail=True)
        path.write_text(json.dumps(candidate), encoding="utf-8")
        result = self.cli("stage", "M", path)
        self.cli("reject", "M", result["token"], "--by", "test")
        self.cli("export", "M", self.root / "invalid.csv", fail=True)


@unittest.skipUnless(find_spec("mcp"), "optional mcp dependency")
class MCP(unittest.IsolatedAsyncioTestCase):
    async def test_real_stdio_exchange(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "store.db"
            with database(path, create=True) as db:
                snap = db.add("A", demo.QUESTION, demo.GRAPH)
                db.add("B", "Another private case", demo.GRAPH)
            spec = StdioServerParameters(command=sys.executable,
                                        args=["-m", "maltego_research", "--db", str(path), "mcp", "A"])
            async with stdio_client(spec) as streams, ClientSession(*streams) as client:
                await client.initialize()
                names = {t.name for t in (await client.list_tools()).tools}
                self.assertEqual(names, {"read_snapshot", "neighbors", "stage_review"})
                result = await client.call_tool("read_snapshot", {})
                self.assertFalse(result.isError, result)
                data = result.structuredContent
                self.assertEqual(data["case_id"], "A")
                self.assertEqual(data["snapshot"], digest(snap))
                self.assertNotIn("Another private case", json.dumps(data))
                self.assertNotIn("refs", data)
                result = await client.call_tool("neighbors", {"entity_id": "E2"})
                self.assertEqual(result.structuredContent["links"], snap["links"])
                proposal = demo.sample(snap)
                del proposal["case_id"]
                stale = await client.call_tool("stage_review", dict(proposal, snapshot="stale"))
                self.assertTrue(stale.isError)
                result = await client.call_tool("stage_review", proposal)
                self.assertFalse(result.isError, result)
                self.assertEqual(result.structuredContent["state"], "pending")
            with database(path, readonly=True) as db:
                with self.assertRaises(Invalid):
                    db.approved("A")
                self.assertEqual(len(db.inspect("A")["proposals"]), 1)
                self.assertFalse(db.inspect("B")["proposals"])


class SDK(unittest.TestCase):
    def test_selection_snapshot(self):
        nodes = [SimpleNamespace(maltego_entity_id=i, TYPE_NAME="maltego.Phrase", value=i)
                 for i in ("b", "a")]
        edge = SimpleNamespace(maltego_link_id="e", source_id="b", target_id="a", is_reversed=True, label="test")
        selection = SimpleNamespace(entities=nodes, links=[edge])
        raw = sdk.selection(selection)
        with tempfile.TemporaryDirectory() as tmp, database(Path(tmp)/"s.db", create=True) as db:
            snap = db.add("SDK", "Review", raw)
            self.assertEqual(snap["links"][0]["source"], "E1")
            with self.assertRaises(Invalid):
                sdk.reviewed_rows(db, "SDK", "Review", raw)
            token = db.stage("SDK", demo.sample(snap), "fixture")
            db.decide("SDK", token, True, "me")
            nodes.reverse()
            self.assertTrue(sdk.reviewed_rows(db, "SDK", "Review", sdk.selection(selection)))
            edge.label = "changed"
            with self.assertRaises(Invalid):
                sdk.reviewed_rows(db, "SDK", "Review", sdk.selection(selection))

    def test_registration_contract(self):
        import asyncio
        import types
        transforms = {}

        class Phrase:
            TYPE_NAME = "maltego.Phrase"

            def __init__(self, value):
                self.maltego_entity_id = value
                self.value = value

        class Graph:
            def __init__(self):
                self.entities = []
                self.links = []

            def add_entity(self, value):
                self.entities.append(value)
                return value

            def add_link(self, left, right, label):
                self.links.append((left.value, right.value, label))

        def register_transform(display_name):
            def register(func):
                transforms[func.__name__] = func
                return func
            return register

        modules = {k: types.ModuleType(k) for k in ("maltego", "maltego.server")}
        modules["maltego.server"].MaltegoGraph = Graph
        modules["maltego.server"].MaltegoEntity = {"maltego.Phrase": Phrase}
        modules["maltego.server"].register_transform = register_transform
        with tempfile.TemporaryDirectory() as tmp, patch.dict(sys.modules, modules):
            path = Path(tmp) / "sdk.db"
            sdk.register(path, "LAB", "Question?")
            graph = Graph()
            graph.add_entity(Phrase("Test"))
            result = asyncio.run(transforms["capture_selection"](graph))
            self.assertEqual(result.value, "LAB")
            with database(path) as db:
                reply = demo.sample(db.snapshot("LAB"))
                reply["items"] = [{"kind": "test", "text": "Test again", "evidence_ids": ["E1"]}]
                token = db.stage("LAB", reply, "fixture")
                db.decide("LAB", token, True, "me")
            output = asyncio.run(transforms["show_approved_review"](graph))
            self.assertEqual(len(output.entities), 3)
            self.assertEqual(output.links[-1][-1], "cited by")

    @unittest.skipUnless(find_spec("maltego"), "optional maltego-transforms dependency")
    def test_real_sdk_types(self):
        import asyncio
        from maltego.server import MaltegoEntity, MaltegoGraph

        Phrase = MaltegoEntity["maltego.Phrase"]

        graph = MaltegoGraph()
        left = graph.add_entity(Phrase("first"))
        right = graph.add_entity(Phrase("second"))
        graph.add_link(left, right, label="precedes")
        data = sdk.selection(graph)
        self.assertEqual(data["links"][0]["sourceId"], left.maltego_entity_id)
        self.assertEqual(data["links"][0]["label"], "precedes")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.sqlite3"
            capture, review = sdk.register(path, "TEST", "Question?")
            self.assertEqual(asyncio.run(capture(graph)).value, "TEST")
            with database(path) as db:
                proposal = demo.sample(db.snapshot("TEST"))
                token = db.stage("TEST", proposal, "fixture")
                db.decide("TEST", token, True, "test")
            returned = asyncio.run(review(graph))
            self.assertEqual(len(returned.entities), 10)
            self.assertEqual(len(returned.links), 22)
