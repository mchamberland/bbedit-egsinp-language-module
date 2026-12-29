"""Run with: python3 -m unittest discover tests"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "server"))

from egsinp_checks import check, included_documents  # noqa: E402
from egsinp_completion import complete, describe  # noqa: E402
from egsinp_format import FormatError, indent, uses_tabs  # noqa: E402
from egsinp_navigation import (RenameError, find_definitions, find_references,  # noqa: E402
                               rename, renameable, symbols)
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

    def test_shape_to_include(self):
        # A shape in a file of its own, for another file to include
        text = ":start shape:\n type = cylinder\n radius = 0.04\n height = 0.45\n:stop shape:\n"
        self.assertEqual(messages(text), [])
        self.assertEqual(messages(text.replace("radius", "raduis")),
                         ["Unknown input 'raduis' in 'shape'. Closest match: 'radius'"])

    def test_inputs_of_all_geometries(self):
        new = """radii = 0.5
        boundary tolerance = 1e-5
        set relative density = 0 1.1
        :start replica:
            type = line
            number of copies = 2
            translation delta = 1 0 0
        :stop replica:"""
        self.assertEqual(messages(GOOD.replace("radii = 0.5", new)), [])

    def test_shape_libraries(self):
        text = """:start shape:
 library = egs_cylinder_shape
 radius = 0.04
 height = 0.45
:stop shape:
"""
        self.assertEqual(messages(text), [])
        self.assertEqual(messages(text.replace(" height = 0.45\n", "")),
                         ["Missing input 'height' in 'shape'"])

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

    def test_egs_brachy_inputs(self):
        text = """# application: egs_brachy
:start run control:
    ncase = 1
    store geometry steps = yes
:stop run control:
:start scoring options:
    output metadata files = no
    :start absolute dose:
        air kerma strength = 1
        treatment time = permanent
    :stop absolute dose:
:stop scoring options:
:start variance reduction:
    :start particle recycling:
        times to reuse recycled particles = 1
        rotate recycled particles = yes
        allow asymmetric source = yes
    :stop particle recycling:
:stop variance reduction:
"""
        self.assertEqual(messages(text), [])
        self.assertEqual(messages(text.replace("        treatment time = permanent\n", "")),
                         ["Missing input 'treatment time' in 'absolute dose'"])

    def test_source_model_data(self):
        data = """:start source data:
    nuclide = Co-60
    air kerma per history = 4.2361E-13
:stop source data:
:start tg43 data:
    source type = line
    active length = 0.35
:stop tg43 data:
"""
        geometry = ":start geometry:\n library = egs_spheres\n name = a\n radii = 1\n%s:stop geometry:\n"
        # At the top of a file to include, and in a geometry
        for text in (data, ":start geometry definition:\n" + geometry % data
                     + ":stop geometry definition:\n"):
            self.assertEqual(messages(text), [])
            self.assertEqual(messages(text.replace("active length", "active lenght")),
                             ["Unknown input 'active lenght' in 'tg43 data'."
                              " Closest match: 'active length'"])
            self.assertEqual(messages(text.replace("= line", "= lines")),
                             ["'lines' is not one of the values of 'source type': line, point"])
            # Other applications do not read these blocks
            found = messages("# application: egs_chamber\n" + text)
            self.assertEqual(len([m for m in found if m.startswith("Unknown block")]), 2, found)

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


class Navigation(unittest.TestCase):
    LOOP = """\
:start input loop:
    loop count = 2
    loop variable = 0 i 1 1
    :start geometry:
        name = ball_$(i)
    :stop geometry:
:stop input loop:
:start geometry:
    name = all
    geometries = ball_1 ball_2
:stop geometry:
"""

    def test_definition(self):
        (path, _, start, end), = find_definitions(GOOD, GOOD.rindex("phantom"), ".")
        self.assertIsNone(path)
        self.assertEqual((start, GOOD[start:end]), (GOOD.index("phantom"), "phantom"))

    def test_definition_in_loop(self):
        (_, _, start, end), = find_definitions(self.LOOP, self.LOOP.index("ball_2"), ".")
        self.assertEqual(self.LOOP[start:end], "ball_$(i)")

    def test_definition_in_included_file(self):
        with tempfile.TemporaryDirectory() as folder:
            part = Path(folder, "part.geom")
            part.write_text(":start geometry:\n name = other\n:stop geometry:\n")
            text = "include file = part.geom\nsimulation geometry = other\n"
            (path, content, start, end), = find_definitions(text, text.index("other"), folder)
            self.assertEqual((path, content[start:end]), (str(part), "other"))
            self.assertEqual(find_definitions(text, 18, folder)[0][0], str(part))

    def test_references(self):
        places = find_references(GOOD, GOOD.index("phantom"))
        self.assertEqual([GOOD[a:b] for a, b in places], ["phantom", "phantom"])
        self.assertEqual(len(find_references(GOOD, GOOD.index("phantom"), False)), 1)
        self.assertEqual(find_references(GOOD, GOOD.index("radii")), [])

    def test_name_with_spaces(self):
        text = GOOD.replace("phantom", "water  box").replace("geometry = water  box",
                                                             "geometry = water box")
        self.assertEqual(messages(text), [])
        places = rename(text, text.index("water"), "test")
        self.assertEqual([text[a:b] for a, b in places], ["water  box", "water box"])
        self.assertEqual(messages(text.replace("geometry = water box", "geometry = water")),
                         ["No geometry is named 'water'"])

    def test_file_included_twice(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "a.geom").write_text("include file = c.geom\n")
            Path(folder, "b.geom").write_text("include file = c.geom\ninclude file = a.geom\n")
            Path(folder, "c.geom").write_text("include file = b.geom\n")
            found = included_documents(parse("include file = a.geom\ninclude file = b.geom\n"),
                                       folder)
            self.assertEqual([Path(f[0]).name for f in found], ["a.geom", "c.geom", "b.geom"])

    def test_kinds_are_separate(self):
        text = (":start source:\n name = a\n:stop source:\n:start geometry:\n name = a\n"
                ":stop geometry:\nsimulation source = a\nsimulation geometry = a\n")
        self.assertEqual(find_references(text, text.index("a\n")),
                         [(text.index("a\n"), text.index("a\n") + 1),
                          (text.index("source = a") + 9, text.index("source = a") + 10)])

    def test_rename(self):
        self.assertEqual(len(rename(GOOD, GOOD.index("phantom"), "water")), 2)
        for new in ("", "a b", "a,b", "ball"):
            with self.assertRaises(RenameError):
                rename(GOOD, GOOD.index("phantom"), new)

    def test_not_renameable(self):
        for text, name in ((self.LOOP, "ball_1"), (self.LOOP, "ball_$"), (GOOD, "radii")):
            with self.assertRaises(RenameError):
                renameable(text, text.index(name))

    def test_symbols(self):
        (name, title, *_, children), = symbols(GOOD)
        self.assertEqual(name, "geometry definition")
        self.assertEqual([c[:2] for c in children], [("phantom", "geometry"), ("ball", "GEOMETRY")])


class Format(unittest.TestCase):
    @staticmethod
    def apply(text, *options):
        for start, end, new in reversed(indent(text, *options)):
            text = text[:start] + new + text[end:]
        return text

    def test_indent(self):
        flat = "\n".join(line.lstrip() for line in GOOD.split("\n"))
        flat = flat.replace("\n0, 1", "\n           0, 1")
        self.assertEqual(self.apply(flat), GOOD)
        self.assertEqual(self.apply(GOOD), GOOD)

    def test_tabs_and_comments(self):
        text = ":start a:\n# off = 1\n  # note\n  b = 1\n/* x\n  y */\n:stop a:\n"
        self.assertEqual(self.apply(text, "\t"),
                         ":start a:\n# off = 1\n\t# note\n\tb = 1\n/* x\n  y */\n:stop a:\n")

    def test_uses_tabs(self):
        self.assertFalse(uses_tabs("a\n  b\n  c\n\td\n", True))
        self.assertTrue(uses_tabs("a\n\tb\n", False))
        self.assertTrue(uses_tabs("a\nb\n", True))

    def test_unbalanced(self):
        with self.assertRaises(FormatError):
            indent(":start a:\n")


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
            {"id": 5, "method": "textDocument/formatting",
             "params": {"textDocument": {"uri": uri}, "options": {"tabSize": 2, "insertSpaces": True}}},
            {"id": 6, "method": "textDocument/documentSymbol", "params": {"textDocument": {"uri": uri}}},
            {"id": 7, "method": "textDocument/prepareRename",
             "params": {"textDocument": {"uri": uri}, "position": {"line": 2, "character": 5}}},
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
        while len(answers) < 8:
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
        self.assertEqual(answers[5]["result"], [
            {"range": {"start": {"line": 2, "character": 0}, "end": {"line": 2, "character": 4}},
             "newText": "  "}])
        self.assertEqual(answers[6]["result"][0]["name"], "run control")
        self.assertEqual(answers[7]["error"]["code"], -32803)
        problems = answers["textDocument/publishDiagnostics"]["params"]["diagnostics"]
        typo = [p for p in problems if "ncse" in p["message"]][0]
        self.assertEqual(typo["range"], {"start": {"line": 2, "character": 4},
                                         "end": {"line": 2, "character": 8}})


if __name__ == "__main__":
    unittest.main()
