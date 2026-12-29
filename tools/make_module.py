#!/usr/bin/env python3
"""Generate the BBEdit language module from the input definitions in schema/.

    python3 tools/make_module.py
"""
import json
import plistlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "egsinp.plist"

# Characters of a word. Space is one of them so that a whole delimiter, such as
# ":start geometry definition:", can be a keyword. space() keeps all the other
# spaces, and the indentation, out of the words.
WORD = "A-Za-z0-9_: "

# Used in input files, but not among the allowed values of a definition
EXTRA_NAMES = {"EGS_cSpheres", "egs_point_shape"}

# Blocks without a definition, or whose title in the definitions is a
# placeholder. From the first version of this module, made by hand, except
# "source data" and "tg43 data", which egs_brachy reads in geometries.
EXTRA_TITLES = {
    "bounding shape", "CT data inputs", "geometry tester", "hownear test",
    "howfar test", "input loop", "inscribed geometries", "inside test",
    "MC transport parameters", "Monte Carlo inputs", "muen data inputs",
    "photon cross section inputs", "recycling inputs", "run mode inputs",
    "source data", "source inputs", "spectrum scoring options", "tg43 data",
    "view control", "volume correction inputs",
}
PLACEHOLDER_TITLES = {"myMediumName"}

# The comments that egs++ removes from input files (EGS_InputPrivate::
# getCleanInputString)
COMMENT = r"(?:\#|!|//).*$ | /\*(?s:.*?)\*/"
TAG = r"^[ \t]*+[^\s:=\#!/][^=\n\#!:]*(?==)"
# An input block, from :start to the matching :stop. BBEdit folds it, and lists
# it in the function menu. BBEdit does not look for functions inside the text
# that the pattern matches, so nested blocks would be ignored: the block is
# matched in a lookahead, and the pattern itself ends before any nested block.
# The string-based keys (Open Statement Blocks) do not work for :start and :stop.
BLOCK = r"""(?imx:
    (?=
        (?P<function>
            :start[ \t]++[^:\n]++:
            (?: (?P>comment) | (?!:st(?:art|op)\b)(?s:.) | (?P>function) )*+
            :stop\b[^:\n]*+:?
        )
    )
    :start[ \t]++
    # Listed with the value of its name input if that comes before any nested
    # block, with its title otherwise
    (?:
        [^:\n]++:
        (?: (?P>comment) | (?! :st(?:art|op)\b | ^[ \t]*name[ \t]*= )(?s:.) )*+
        ^[ \t]*name[ \t]*=[ \t]*
    )?+
    (?P<function_name> [^\s:\#!]++ (?: [ \t]++[^\s:\#!]++ )*+ )
)"""


def space(titles):
    """Pattern of the spaces that are not inside a delimiter with a known title.

    They are matched as strings, which has no visible effect. In a delimiter
    with another title, such as the name of a medium, :start and :stop are then
    separate words, and are still colored.
    """
    known = "|".join(re.escape(t) for t in titles)
    return (rf"^[ \t]++ | (?<=:start|:stop)[ \t]++(?!(?:{known}):)"
            r" | [ \t]++(?![^:=\n\#!]*:)")


def blocks(block):
    yield block
    for child in block["blocks"]:
        yield from blocks(child)


def definitions():
    for path in sorted((ROOT / "schema").glob("*.json")):
        for section in json.loads(path.read_text())["sections"]:
            for top in section["blocks"]:
                yield from blocks(top)


def names():
    """Names of the libraries and the types of objects, such as EGS_XPlanes."""
    found = set(EXTRA_NAMES)
    for block in definitions():
        for single in block["inputs"]:
            if single["tag"] in ("library", "type"):
                found.update(single["values"])
    # Other values, such as "surface count", are ordinary words
    return sorted((n for n in found if re.fullmatch(r"(?i:egs|eb|iaea)_\w+", n)),
                  key=lambda n: (n.lower(), n))


def titles():
    """Titles of the input blocks. Case does not matter.

    The ones with other characters than WORD, such as "xy-profile", are left out.
    """
    found = {t.lower() for t in EXTRA_TITLES}
    found.update(b["title"].lower() for b in definitions()
                 if b["title"] not in PLACEHOLDER_TITLES)
    return sorted(t for t in found if re.fullmatch(f"[{WORD}]+", t))


def main():
    known = titles()
    keywords = [f":{k} {t}:" for t in known for k in ("start", "stop")]
    module = {
        "BBEditDocumentType": "CodelessLanguageModule",
        "BBLMLanguageDisplayName": "EGS Input",
        "BBLMLanguageCode": "EGSi",
        "BBLMColorsSyntax": True,
        "BBLMIsCaseSensitive": False,
        "BBLMScansFunctions": True,
        "BBLMCommentLineDefault": "#",
        "BBLMSuffixMap": [{"BBLMLanguageSuffix": s}
                          for s in (".egsinp", ".geom", ".shape", ".source")],
        "BBLMKeywordList": [":start", ":stop"] + keywords,
        "BBLMPredefinedNameList": names(),
        "BBLMLanguageServerInfo": {
            "ServerCommand": "egsinp-ls",
            "ServerLanguageID": "egsinp",
        },
        "Language Features": {
            "Identifier and Keyword Character Class": WORD,
            "Comment Pattern": f"(?mx: {COMMENT} )",
            "String Pattern": f"(?imx: {TAG} | {space(known)} )",
            "Function Pattern": BLOCK,
            "Skip Pattern": "(?x: (?P>comment) )",
        },
    }
    with OUTPUT.open("wb") as f:
        plistlib.dump(module, f, sort_keys=False)
    print(f"{OUTPUT.name}: {len(module['BBLMPredefinedNameList'])} names, {len(known)} block titles")


if __name__ == "__main__":
    main()
