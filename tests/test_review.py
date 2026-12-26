import csv
import io
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

from maltego_research import codex, demo, local
from maltego_research.ingest import read_graph, normalize
from maltego_research.model import Invalid, case_key, encode, validate
from maltego_research.output import table
from maltego_research.store import database


class Workflow(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "folder #1" / "reviews.sqlite3"
        self.store = database(self.path, create=True)
        self.db = self.store.__enter__()
        self.addCleanup(self.store.__exit__, None, None, None)
        self.snap = self.db.add("A", demo.QUESTION, demo.GRAPH)
        self.sample = demo.sample(self.snap)

    def stage(self):
        return self.db.stage("A", self.sample, {"channel": "synthetic"})

    def test_separate_cases_and_immutable_inputs(self):
        with self.assertRaises(Invalid):
            self.db.add("A", "new", demo.GRAPH)
        self.db.add("B", demo.QUESTION, demo.GRAPH)
        token = self.stage()
        for bad in ["B", "unknown"]:
            with self.assertRaises(Invalid):
                self.db.decide(bad, token, True, "operator")
        with self.assertRaises(Invalid):
            self.db.stage("B", self.sample, "x")

    def test_references_and_fields(self):
        bad = [{"kind": "fact"}, {"text": "<script>"}, {"text": "a\nb"}, {"text": "x"*241},
               {"extra": True}, {"evidence_ids": ["E1", "E1"]}, {"evidence_ids": ["R1"]},
               {"evidence_ids": []}, {"evidence_ids": [2]}, {"evidence_ids": ["L2"]}]
        for changes in bad:
            with self.subTest(changes=changes), self.assertRaises(Invalid):
                validate(self.snap, dict(self.sample, items=[{**self.sample["items"][0], **changes}]))

    def test_schema_bounds(self):
        for change in ({"items": []}, {"items": self.sample["items"]*2}, {"methods": []},
                       {"items": self.sample["items"]*3}, {"snapshot": "stale"}, {"extra": 1}):
            with self.subTest(change=change), self.assertRaises(Invalid):
                validate(self.snap, dict(self.sample, **change))

    def test_rejected_cannot_reappear(self):
        token = self.stage()
        with self.assertRaises(Invalid):
            self.db.approved("A")
        self.db.decide("A", token, False, "me", "unfounded")
        with self.assertRaises(Invalid):
            self.db.decide("A", token, True, "me")
        with self.assertRaises(Invalid):
            self.stage()
        self.assertEqual(self.db.inspect("A")["proposals"][0]["note"], "unfounded")
        with self.assertRaises(Invalid):
            self.db.approved("A")

    def test_no_second_approval(self):
        token = self.stage()
        other = self.db.stage("A", self.sample, {"channel": "file"})
        with self.assertRaises(Invalid):
            self.db.decide("A", token[:10], True, "me")
        self.db.decide("A", token, True, "me")
        with self.assertRaises(Invalid):
            self.db.decide("A", other, True, "me")
        self.assertEqual(self.db.approved("A")[1]["token"], token)
        with self.assertRaises(Invalid):
            self.db.stage("A", self.sample, "again")

    def test_integrity_on_read_and_approval(self):
        token = self.stage()
        with self.db.db:
            self.db.db.execute("UPDATE proposals SET source='{}'")
        with self.assertRaises(Invalid):
            self.db.decide("A", token, True, "me")
        with self.db.db:
            self.db.db.execute("UPDATE cases SET refs='{}'")
        with self.assertRaises(Invalid):
            self.db.inspect("A")

    def test_post_approval_mutation(self):
        self.db.decide("A", self.stage(), True, "me")
        self.sample["items"][0]["text"] = "altered"
        with self.db.db:
            self.db.db.execute("UPDATE proposals SET body=?", (encode(self.sample),))
        with self.assertRaises(Invalid):
            self.db.approved("A")

    def test_no_double_run(self):
        with database(self.path) as other, self.db.reserve("A", 10):
            with self.assertRaises(Invalid), other.reserve("A", 10):
                pass
        with self.db.reserve("A", 10):
            pass
        self.stage()
        with self.assertRaises(Invalid), self.db.reserve("A", 10):
            pass

    def test_csv_and_xml(self):
        self.sample["items"][0]["text"] = 'Cache & batch, "Пример"'
        self.db.decide("A", self.stage(), True, "me")
        data = table(*self.db.approved("A"))
        rows = list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))
        self.assertEqual(22, len(rows))
        self.assertEqual(10, len({r[k] for r in rows for k in ("source", "target")}))
        self.assertEqual(sum(r["relation"] == "cited by" for r in rows), 11)
        root = ET.fromstring(local.transform(["read", self.path, "A", "other=ignored"]))
        self.assertEqual(len(root.findall(".//Entity")), 6)
        self.assertIn('Cache & batch, "Пример"', root.findtext(".//Value"))
        self.assertEqual(root.find(".//Entity").attrib["Type"], "maltego.Phrase")
        exported = self.path.parent / "review.csv"
        exported.write_bytes(data)
        with self.assertRaises(Invalid):
            normalize("NEW", "Review", read_graph(exported))

    def test_csv_safe_prefix(self):
        raw = {"entities": [{"id": "1", "value": "=1+2"}], "links": []}
        snap = self.db.add("SAFE", "Check", raw)
        body = demo.sample(snap)
        body["items"] = [{"kind": "test", "text": "-1+2", "evidence_ids": ["E1"]}]
        token = self.db.stage("SAFE", body, "fixture")
        self.db.decide("SAFE", token, True, "me")
        data = table(*self.db.approved("SAFE"))
        for row in csv.reader(io.StringIO(data.decode("utf-8-sig"))):
            self.assertTrue(all(cell[0] not in "=+-@" for cell in row))

    def test_xml_failure_closed(self):
        for key in ["A", "unknown", "../case", "--help", "A & B"]:
            result = subprocess.run([sys.executable, "-m", "maltego_research.local", "read",
                                     str(self.path), key], capture_output=True, check=True)
            self.assertFalse(result.stderr)
            root = ET.fromstring(result.stdout)
            self.assertFalse(root.findall(".//Entity"))
            self.assertTrue(root.findtext(".//UIMessage"))

    def test_fixed_propose_scope(self):
        with patch("maltego_research.local.run_case", return_value="token") as run:
            with self.assertRaises(Invalid):
                local.transform(["propose", self.path, "A", "B"])
            run.assert_not_called()
            result = local.transform(["propose", self.path, "A", "A", "--db", "/tmp"])
            run.assert_called_once()
            self.assertIn("staged", ET.fromstring(result).findtext(".//UIMessage"))
            self.assertFalse(ET.fromstring(result).findall(".//Entity"))

    def test_readonly(self):
        with database(self.path, readonly=True) as db, self.assertRaises(sqlite3.OperationalError):
            db.stage("A", self.sample, "x")
        for invalid in ["./a", "a b", "a\n", "-x", ""]:
            with self.assertRaises(Invalid):
                case_key(invalid)

    def test_codex_contract(self):
        def fake(args, **opts):
            self.assertIn("$cognitive-research:research-investigator", args[-1])
            self.assertNotIn(demo.QUESTION, " ".join(args))
            self.assertIn(demo.QUESTION, opts["input"].decode())
            self.assertIn("read-only", args)
            self.assertNotIn("shell", opts)
            self.assertNotIn("synthetic", args[-1])
            out = Path(args[args.index("--output-last-message")+1])
            out.write_text(encode(self.sample), encoding="utf-8")
            return subprocess.CompletedProcess(args, 0)
        with patch.object(codex, "executable", return_value="codex"), patch.object(
            codex, "discover", return_value={"methods_available": ["strong-inference"]}
        ), patch("subprocess.run", side_effect=fake):
            token = codex.run_case(self.db, "A")
            self.assertEqual(self.db.inspect("A")["proposals"][0]["token"], token)
            with self.assertRaises(Invalid):
                self.db.approved("A")

    def test_disabled_method_stops_before_inference(self):
        with patch.object(codex, "executable", return_value="codex"), patch.object(
            codex, "discover", return_value={"methods_available": ["strong-inference"]}
        ), patch("subprocess.run") as launch:
            with self.assertRaises(Invalid):
                codex.run_case(self.db, "A", method="unavailable")
            launch.assert_not_called()
        self.assertEqual(self.db.inspect("A")["proposals"], [])

    def test_codex_failures_do_not_stage(self):
        for result in (subprocess.TimeoutExpired("codex", 1), subprocess.CompletedProcess([], 1),
                       subprocess.CompletedProcess([], 0)):
            with patch.object(codex, "executable", return_value="codex"), patch.object(
                codex, "discover", return_value={"methods_available": ["strong-inference"]}
            ), patch("subprocess.run", side_effect=[result]), self.assertRaises(Invalid):
                codex.run_case(self.db, "A")
        self.assertEqual(self.db.inspect("A")["proposals"], [])
