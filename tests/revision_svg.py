"""Read comparison SVGs as XML and check annotations against the current graph."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from xml.etree import ElementTree


BINARY = Path(__file__).resolve().parents[1] / "rankline"
BASE = """title "First"
node a "Start"
node b "Original"
node c "Removed"
a -> b "Old"
a -> c
b -> b "Kept"
"""
CURRENT = """title "Second"
node a "Start"
node b "Next <script>"
node d "Déjà"
a -> b "A & B"
b -> b "Kept"
b -> d
"""


class RevisionSVG(unittest.TestCase):
    def render(self, base, graph, *args):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "old.rank"
            source.write_text(base, encoding="utf-8")
            path = Path(folder) / "layout.json"
            p = subprocess.run([BINARY, "--compare", source, "--report", path, *args],
                               input=graph.encode(), capture_output=True, check=True, timeout=10)
            root = ElementTree.fromstring(p.stdout)
            self.assertEqual(root.findall(".//{*}script"), [])
            return root, json.loads(path.read_bytes())

    def test_viewport_key_and_object_status(self):
        for theme in ("light", "dark", "mono"):
            for direction in ("tb", "bt", "lr", "rl", "auto"):
                with self.subTest(theme=theme, direction=direction):
                    root, doc = self.render(BASE, CURRENT, "--theme", theme, "--direction", direction,
                                            "--fit", "640x360", "--geometry", "--transparent")
                    self.assertEqual(root.get("viewBox"), "0 0 640 360")
                    key = root.find(".//{*}g[@class='revision-key']")
                    self.assertEqual([e.text for e in key],
                                     ["+ 2 added", "~ 2 edited", "− 2 removed", "Title changed"])
                    nodes = {e.get("data-id"): e for e in root.findall(".//{*}g[@class='node']")}
                    arrows = {(e.get("data-from"), e.get("data-to")): e for e in
                              root.findall(".//{*}path[@class='edge']")}
                    self.assertEqual({k: v.get("data-change") for k, v in nodes.items()},
                                     {"a": "unchanged", "b": "relabeled", "d": "added"})
                    self.assertEqual({k: v.get("data-change") for k, v in arrows.items()},
                                     {("a","b"): "relabeled", ("b","b"): "unchanged", ("b","d"): "added"})
                    self.assertEqual(nodes["b"].find("{*}title").text, "Next <script>")
                    self.assertTrue(nodes["b"].find("{*}rect").get("stroke-dasharray"))
                    self.assertTrue(arrows["a","b"].get("stroke-dasharray"))
                    label = root.find(".//{*}g[@class='edge-label'][@data-from='a']")
                    self.assertEqual(label.get("data-change"), "relabeled")
                    self.assertEqual(label.find("{*}rect").get("stroke"), arrows["a","b"].get("stroke"))
                    markers = {m.get("id"): m.find("{*}path").get("fill")
                               for m in root.findall(".//{*}marker")}
                    for edge in arrows.values():
                        self.assertEqual(markers[edge.get("marker-end")[5:-1]], edge.get("stroke"))
                    self.assertGreater(min(n["bounds"][1] for n in doc["nodes"]),
                                       max(int(item.get("y")) for item in key))
                    self.assertEqual(len(doc["comparison"]["edges"]), 3)
                    self.assertEqual(len(doc["paths"]), 3)

    def test_no_title_and_no_changes(self):
        for s in ("node s\n", "a -> a\n", "a -> b -> a\n"):
            root, doc = self.render(s, s)
            self.assertTrue(doc["comparison"]["equal"])
            key = root.find(".//{*}g[@class='revision-key']")
            self.assertEqual([e.text for e in key], ["+ 0 added", "~ 0 edited", "− 0 removed"])
            self.assertLess(int(key[0].get("y")), min(n["bounds"][1] for n in doc["nodes"]))

    def test_crossing_marks_keep_change_data(self):
        for theme in ("light", "dark", "mono"):
            root, doc = self.render("a -> y\n", 'a -> y "new"\nb -> x\n',
                                    "--theme", theme, "--passes", "0", "--explain-crossings")
            edges = root.findall(".//{*}path[@class='edge']")
            self.assertEqual([e.get("data-change") for e in edges], ["relabeled", "added"])
            self.assertEqual([e.get("data-crossings") for e in edges], ["1", "1"])
            self.assertEqual(doc["crossings_after"], 1)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
