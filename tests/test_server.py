"""Run with: python3 -m unittest discover tests"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "server"))

from egsinp_checks import check  # noqa: E402
from egsinp_completion import complete, describe  # noqa: E402
from egsinp_parser import parse  # noqa: E402
from egsinp_schema import Schema  # noqa: E402

SCHEMA = Schema(ROOT / "schema")

GOOD = """\
:start geometry definition:
    :start geometry:   # a comment with :start geometry: in it
        library = egs_ndgeometry
        type = EGS_XYZGeometry
        name = phantom
        x-planes = -1,
                   0, 1
        y-planes = -1 1
        z-planes = -1 1
        :start media input:
            media = WATER_0.998
        :stop media input:
    :stop geometry:
    :START GEOMETRY:
        library = egs_spheres
        name = ball
        radii = 0.5
    :STOP GEOMETRY:
    simulation geometry = phantom
:stop geometry definition:
"""


def messages(text, folder="."):
    return [p[3] for p in check(text, SCHEMA, folder)]


class Parser(unittest.TestCase):
    def test_positions_and_continuation(self):
        document = parse(GOOD)
        planes = document.root.blocks[0].blocks[0].get("X-Planes")
        self.assertEqual([w[0] for w in planes.words()], ["-1", "0", "1"])
        for word, start, end in planes.words():
            self.assertEqual(GOOD[start:end], word)

    def test_unbalanced(self):
        self.assertIn("Missing ':stop geometry:'", messages(GOOD.replace("    :stop geometry:\n", "")))
        self.assertIn("No open block to stop: 'geometry'",
                      messages(GOOD.replace(":start geometry:   #", "#")))

    def test_comments(self):
        self.assertEqual(messages("! a = 1\n// :start x:\n/* :start y:\n*/\n"), [])


class Checks(unittest.TestCase):
    def one(self, old, new, expected):
        found = messages(GOOD.replace(old, new))
        self.assertEqual(len(found), 1, found)
        self.assertIn(expected, found[0])

    def test_good(self):
        self.assertEqual(messages(GOOD), [])

    def test_unknown_input(self):
        self.one("radii = 0.5", "radii = 0.5\n midpiont = 0 0 0", "Closest match: 'midpoint'")

    def test_value(self):
        self.one("EGS_XYZGeometry", "EGS_XYZGeometri", "not one of the values of 'type'")

    def test_reference(self):
        self.one("geometry = phantom", "geometry = phantmo", "Closest match: 'phantom'")

    def test_missing_input(self):
        self.one("        name = ball\n", "", "Missing input 'name'")

    def test_unknown_block(self):
        self.one("media input", "media imput", "Unknown block 'media imput' in 'geometry'")

    def test_include(self):
        text = GOOD.replace("simulation geometry = phantom",
                            "include file = part.geom\n    simulation geometry = other")
        with tempfile.TemporaryDirectory() as folder:
            # A file that cannot be read could define anything
            self.assertEqual(messages(text, folder), [])
            part = Path(folder, "part.geom")
            part.write_text(":start geometry:\n name = other\n:stop geometry:\n")
            self.assertEqual(messages(text, folder), [])
            part.write_text("")
            self.assertEqual(messages(text, folder), ["No geometry is named 'other'"])

    def test_input_loop(self):
        text = GOOD.replace("    simulation geometry = phantom", """\
    :start input loop:
        loop count = 3
        loop variable = 0 i 1 1
        :start geometry:
            library = egs_spheres
            name = ball_$(i)
            radii = $(i)
        :stop geometry:
    :stop input loop:
    :start geometry:
        library = egs_gunion
        name = all
        geometries = ball_1 ball_2
    :stop geometry:
    simulation geometry = all""")
        self.assertEqual(messages(text), [])

    def test_other_formats(self):
        self.assertEqual(messages(":start I/O control:\n foo = 1\n:stop I/O control:\n"), [])


class Application(unittest.TestCase):
    BODY = ":start geometry definition:\n source envelope geometry = a\n:stop geometry definition:\n"

    def test_own_inputs(self):
        self.assertEqual(messages(self.BODY), [])
        for header in ("# application: egs_brachy", "! Title\n\n// Application = EGS_Brachy",
                       "/* Title\n * application: egs_brachy */"):
            found = messages(header + "\n" + self.BODY)
            self.assertIn("Missing input 'phantom geometries' in 'geometry definition'", found)
        found = messages("# application: egs_chamber\n" + self.BODY)
        self.assertEqual(len(found), 1)
        self.assertIn("Unknown input 'source envelope geometry'", found[0])

    def test_unknown(self):
        found = messages("# application: egs_brachi\n" + self.BODY)
        self.assertEqual(len(found), 1)
        self.assertIn("Closest match: 'egs_brachy'", found[0])

    def test_only_at_the_top(self):
        self.assertEqual(messages(self.BODY + "# application: egs_chamber\n"), [])
        self.assertEqual(messages("# application: used for the thesis\n" + self.BODY), [])

    def test_completion(self):
        text = "# application: "
        self.assertIn("egs_chamber", [i[0] for i in complete(text, len(text), SCHEMA)])


class Completion(unittest.TestCase):
    def labels(self, text):
        offset = text.index("|")
        text = text.replace("|", "")
        return [i[0] for i in complete(text, offset, SCHEMA)]

    def test_inputs(self):
        found = self.labels(GOOD.replace("radii = 0.5", "ra|"))
        self.assertIn("radii", found)
        self.assertIn(":start media input:", found)
        self.assertNotIn("name", found)         # already there
        self.assertNotIn("x-planes", found)     # of another library

    def test_conditions(self):
        text = ":start geometry:\n library = egs_cylinders\n type = %s\n |\n:stop geometry:\n"
        self.assertIn("axis", self.labels(text % "EGS_Cylinders"))
        self.assertNotIn("axis", self.labels(text % "EGS_XCylinders"))

    def test_values(self):
        self.assertIn("EGS_XYZGeometry", self.labels(GOOD.replace("= EGS_XYZGeometry", "= |")))
        self.assertIn("egs_cones", self.labels(GOOD.replace("= egs_spheres", "= |")))

    def test_names(self):
        self.assertEqual(self.labels(GOOD.replace("geometry = phantom", "geometry = ph|")),
                         ["phantom", "ball"])

    def test_blocks(self):
        self.assertIn(":start run control:", self.labels(GOOD + ":st|"))
        self.assertEqual(self.labels(GOOD.replace("    :STOP GEOMETRY:", "    :stop |")),
                         [":stop GEOMETRY:"])

    def test_comment(self):
        self.assertEqual(self.labels(GOOD.replace("# a comment", "# a |comment")), [])

    def test_block_text(self):
        text = "\t:st"
        item = [i for i in complete(text, 4, SCHEMA) if i[0] == ":start shape:"][0]
        self.assertEqual(item[1:3], (":start shape:\n\t\t$0\n\t:stop shape:", 1))

    def test_describe(self):
        found = describe(GOOD, GOOD.index("type = "), SCHEMA)
        self.assertEqual(GOOD[found[0]:found[1]], "type")
        self.assertIn("Values: EGS_XYZGeometry, EGS_XYZRepeater", found[2])
        self.assertIsNone(describe(GOOD, 0, SCHEMA))


class Protocol(unittest.TestCase):
    def test_session(self):
        uri = "file:///tmp/egs_brachy/a%20file.egsinp"
        text = "# \U0001F600\r\n:start run control:\r\n    ncse = 10\r\n    \r\n:stop run control:\r\n"
        sent = [
            {"id": 1, "method": "initialize", "params": {}},
            {"method": "initialized", "params": {}},
            {"method": "textDocument/didOpen", "params": {"textDocument": {"uri": uri, "text": text}}},
            {"id": 2, "method": "textDocument/completion",
             "params": {"textDocument": {"uri": uri}, "position": {"line": 3, "character": 4}}},
            {"id": 3, "method": "textDocument/unknown", "params": {}},
            {"id": 4, "method": "shutdown"},
        ]
        process = subprocess.Popen([str(ROOT / "server/egsinp-ls")], stdin=subprocess.PIPE,
                                   stdout=subprocess.PIPE)
        self.addCleanup(process.stdout.close)
        for message in sent:
            data = json.dumps({"jsonrpc": "2.0", **message}).encode()
            process.stdin.write(b"Content-Length: %d\r\n\r\n" % len(data) + data)
        process.stdin.flush()
        answers = {}
        while len(answers) < 5:
            length = int(process.stdout.readline().split(b":")[1])
            process.stdout.readline()
            message = json.loads(process.stdout.read(length))
            answers[message.get("id", message.get("method"))] = message
        process.stdin.write(b"Content-Length: 33\r\n\r\n" + b'{"jsonrpc":"2.0","method":"exit"}')
        process.stdin.flush()
        # It must stop by itself, or BBEdit cannot quit
        self.assertEqual(process.wait(10), 0)
        process.stdin.close()

        labels = [i["label"] for i in answers[2]["result"]["items"]]
        self.assertIn("ncase", labels)
        self.assertIn("egsdat file format", labels)     # of egs_brachy
        self.assertEqual(answers[3]["error"]["code"], -32601)
        problems = answers["textDocument/publishDiagnostics"]["params"]["diagnostics"]
        typo = [p for p in problems if "ncse" in p["message"]][0]
        self.assertEqual(typo["range"], {"start": {"line": 2, "character": 4},
                                         "end": {"line": 2, "character": 8}})


if __name__ == "__main__":
    unittest.main()
