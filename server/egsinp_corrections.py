"""Corrections to the definitions in schema/, checked against the EGSnrc code.

Remove a correction when it is fixed in EGSnrc and the schema is updated.
"""
from copy import deepcopy

from egsinp_parser import key

# The code has a default for these: (block, input)
OPTIONAL = {("shape", "axis"), ("source", "charge")}

# The definitions list PRESTA_II and PRESTA_I, which the code does not accept,
# and not NRC: (block, input) -> values
VALUES = {
    ("mctransportparameter", "electron-stepalgorithm"): ["PRESTA-II", "PRESTA-I"],
    ("mctransportparameter", "bremscrosssections"): ["BH", "NIST", "NRC"],
}


def single(tag, description, values=()):
    return {"tag": tag, "required": False, "values": list(values), "depends": [],
            "description": description}


# The values are only examples: the code also accepts other ones, such as the
# prefix of any set of cross section files
OPEN_VALUES = {"photoncrosssections", "comptoncrosssections", "photonuclearcrosssections"}


# Inputs that the code reads, but that have no definition: library -> inputs
LIBRARY_INPUTS = {
    "egs_isotropic_source": [
        single("medium selection", "Include or exclude media of the named geometry, to define a"
               " volume for source particle generation.", ["IncludeSelected", "ExcludeSelected"]),
        single("selected media", "The names of the media for 'medium selection'."),
    ],
    "egs_kerma": [single("emuen file", "The path to a file of E*muen/rho values.")],
    "egs_spheres": [single("type", "The type of spheres.", ["EGS_cSpheres", "shell"])],
}

# The same, for blocks: block -> inputs
BLOCK_INPUTS = {
    "mymediumname": [single("density correction file", "The name of a density correction file."
                            " It is added by egs_view, not by the definitions.")],
    # Read by EGS_BaseGeometry, for all the geometries
    "geometry": [
        single("boundary tolerance", "The distance, in cm, within which a point is taken to be"
               " on a boundary."),
        single("set relative density", "A region or the first and last regions, then their density"
               " relative to that of the medium."),
        single("set B scaling", "A region or the first and last regions, then the scaling factor"
               " of their magnetic field."),
    ],
}

TRANSFORMATION = {
    "title": "transformation", "depends": [], "blocks": [],
    "inputs": [single("translation", "The translation: x, y and z."),
               single("rotation vector", "A vector that is rotated onto the z axis."),
               single("rotation", "2 or 3 rotation angles, or 9 values of a rotation matrix.")],
}

# Blocks that the code reads inside other ones: (library, block) -> blocks
LIBRARY_BLOCKS = {
    ("cavity", "calculationgeometry"): [TRANSFORMATION],
    ("egs_box", "geometry"): [TRANSFORMATION],
}

# The same, for all the libraries of a kind: kind -> blocks
KIND_BLOCKS = {
    "geometry": [{
        "title": "replica", "depends": [], "blocks": [],
        "inputs": [single("type", "How the copies are placed.", ["line", "rotation"]),
                   single("number of copies", "The number of copies."),
                   single("translation delta", "For a line: the translation between copies."),
                   single("first translation", "For a line: the translation of the first copy."),
                   single("rotation axis", "For a rotation: the axis."),
                   single("rotation delta", "For a rotation: the angle between copies."),
                   single("first rotation", "For a rotation: the angle of the first copy.")],
    }],
}

# Blocks that programs read, but that have no definition
KNOWN_BLOCKS = {"viewcontrol", "geometrytester"}

# Blocks of the Mortran user codes and of BrachyDose, which also use .egsinp
# files. Their inputs have no definitions.
OTHER_FORMATS = {"geometricalinputs", "i/ocontrol", "montecarloinputs", "egs-mggeometry",
                 "runmodeinputs", "sourceinputs", "ctdatainputs", "plotcontrol"}


def correct(section, block, application=None, top=True):
    """Correct the data of a block, and of the blocks inside it."""
    title = key(block["title"])
    present = {key(i["tag"]) for i in block["inputs"]}
    extra = BLOCK_INPUTS.get(title, []) + (LIBRARY_INPUTS.get(section["library"], []) if top else [])
    block["inputs"] += [i for i in extra if key(i["tag"]) not in present]
    for item in block["inputs"]:
        name = (title, key(item["tag"]))
        if name in OPTIONAL or "defaults to" in item["description"].lower():
            item["required"] = False
        item["values"] = VALUES.get(name, item["values"])
        # Without a known application, the inputs that only one needs are optional
        if section["kind"] == "application" and not application:
            item["required"] = False
    titles = {key(b["title"]) for b in block["blocks"]}
    block["blocks"] += [deepcopy(b) for b in LIBRARY_BLOCKS.get((section["library"], title), [])
                        if key(b["title"]) not in titles]
    if section["kind"] == "library" and top:
        block["blocks"] += deepcopy(KIND_BLOCKS.get(title, []))
    for child in block["blocks"]:
        # addRngDefinitionBlock adds the inputs to the block around the one
        # that it creates
        if key(child["title"]) == "rngdefinition" and not child["inputs"]:
            names = {"type", "initialseeds", "highresolution"}
            child["inputs"] = [i for i in block["inputs"] if key(i["tag"]) in names]
            block["inputs"] = [i for i in block["inputs"] if key(i["tag"]) not in names]
            # The Sobol sequence can be used too, see volcor.h
            child["inputs"].append(single("initial seed", "The initial seed of the Sobol sequence."))
            for item in child["inputs"]:
                if key(item["tag"]) == "type":
                    item["values"] = ["sobol", "ranmar"]
                item["required"] = False
        correct(section, child, application, False)
