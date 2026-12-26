from pathlib import Path
import tempfile
import unittest

from maltego_research import demo
from maltego_research.ingest import normalize, read_graph
from maltego_research.model import Invalid, decode, encode, read_text

ROOT = Path(__file__).resolve().parents[1]


class ImportChecks(unittest.TestCase):
    def load(self, content, extension="csv", **kwargs):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / ("export." + extension)
            src.write_bytes(content.encode("utf-8-sig"))
            return normalize("CASE", "Why?", read_graph(src, **kwargs))

    def test_grouped_and_embedded_links(self):
        snap, refs = self.load("maltego.Phrase,Text,Other\nEntityID,text,unused\n"
                               "abc,first,SECRET\n\nmaltego.Test,Title\nEntityID,title\n"
                               "def,second\n\nMaltego Link,Source Entity,Target Entity,Label\n"
                               "LinkID,SourceEntityID,TargetEntityID,maltego.link.label\n"
                               "xyz,def,abc,tests\n")
        self.assertEqual(refs, {"E1": "abc", "E2": "def", "L1": "xyz"})
        self.assertEqual(snap["links"], [{"source": "E2", "target": "E1", "label": "tests", "id": "L1"}])
        self.assertEqual(snap["entities"][1]["type"], "maltego.Test")
        for secret in ("SECRET", "abc", "def", "xyz"):
            self.assertNotIn(secret, encode(snap))

    def test_flat_and_links(self):
        graph = read_graph(ROOT / "examples/entities.csv", ROOT / "examples/links.csv")
        snapshot, refs = normalize("Bench", "Check", graph)
        self.assertEqual(refs["L2"], "b1")
        self.assertEqual(snapshot["entities"][2]["observed_at"], "2026-01-02")
        self.assertNotIn("omitted", encode(snapshot))
        self.assertEqual(snapshot["links"][1]["target"], "E3")

    def test_names_and_values_only(self):
        snapshot, _ = self.load('Source Entity;Target Entity\nA;"B; C"\nA;Б\n')
        self.assertEqual([x["value"] for x in snapshot["entities"]], ["A", "B; C", "Б"])
        self.assertEqual(snapshot["links"][0]["label"], "linked to")

    def test_explicit_value_field(self):
        text = "EntityID,EntityType,metric\n12,bench.Score,82\n"
        with self.assertRaises(Invalid):
            self.load(text)
        snapshot, _ = self.load(text, value_field="metric")
        self.assertEqual(snapshot["entities"][0]["value"], "82")

    def test_v3_graph_envelope(self):
        source = {"input": {"graph": {
            "entities": [{"id": "a", "type": "maltego.Phrase", "valueRef": "text",
                          "properties": [{"name": "text", "value": "ok"}, {"name": "extra", "value": "hidden"}]},
                         {"id": 2, "value": 0}],
            "links": [{"sourceId": "a", "targetId": 2, "properties": [
                {"name": "maltego.link.is_reversed", "value": True},
                {"name": "maltego.link.label", "value": "measures"}]}]}}}
        snap, _ = self.load(encode(source), "mtgj")
        self.assertNotIn("hidden", encode(snap))
        self.assertEqual(snap["entities"][1]["value"], "0")
        self.assertEqual(snap["links"][0]["label"], "measures")
        self.assertEqual(snap["links"][0]["source"], "E2")

    def test_duplicate_keys_and_invalid_documents(self):
        for text in ['{"a":1,"a":2}', "NaN", "null", '{"entities":[]}', '{"nodes": []}', "[]"]:
            with self.subTest(text=text), self.assertRaises(Invalid):
                self.load(text, "json")

    def test_csv_errors(self):
        for text in ["bad,data\nok,2", 'source,target\n"unclosed,a', "source,target\nx,,",
                     "source,target\nx,y,z", "EntityID,value,value\nx,y,y\n"]:
            with self.subTest(text=text), self.assertRaises(Invalid):
                self.load(text)

    def test_invalid_ref_or_duplicate_id(self):
        for graph in [
            {**demo.GRAPH, "entities": demo.GRAPH["entities"] * 2},
            {**demo.GRAPH, "links": demo.GRAPH["links"] * 2},
            {**demo.GRAPH, "links": [{"source": "off", "target": "ghost"}]},
            {**demo.GRAPH, "links": [{"source": "off", "target": "on", "isReversed": "false"}]},
        ]:
            with self.subTest(graph=graph), self.assertRaises(Invalid):
                normalize("ID", "Why?", graph)

    def test_input_limits(self):
        with self.assertRaises(Invalid):
            read_text(ROOT / "examples/benchmark.json", 10)
        with self.assertRaises(Invalid):
            normalize("ID", "Why?", {"entities": [{"id": i, "value": "x"*300} for i in range(390)], "links": []})
        with self.assertRaises(Invalid):
            normalize("ID", "Why?", {"entities": [None]*401, "links": []})

    def test_no_generated_input(self):
        with self.assertRaises(Invalid):
            self.load('source,target\nCase,[MR:abc:R1] Model hypothesis\n')

    def test_example(self):
        self.assertEqual(decode(read_text(ROOT / "examples/benchmark.json")), demo.GRAPH)
