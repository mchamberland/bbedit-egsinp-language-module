"""The input definitions in schema/, and how they apply to an input file."""
import json
from copy import copy
from pathlib import Path

from egsinp_corrections import correct, geometry_blocks
from egsinp_parser import key

# Blocks defined by the library that they name, and the block that holds them
LIBRARY_BLOCKS = {"geometry": "geometrydefinition", "source": "sourcedefinition",
                  "ausgabobject": "ausgabobjectdefinition", "shape": None}
LOOP_INPUTS = {"loopcount", "loopvariable"}


class SingleInput:
    def __init__(self, data):
        self.tag = data["tag"]
        self.required = data["required"]
        self.values = list(data["values"])
        self.depends = data["depends"]
        self.description = data["description"]

    def merge(self, other):
        # Any value is allowed if it is in one of the definitions
        if not self.values or not other.values:
            self.values = []
        else:
            known = {key(v) for v in self.values}
            self.values += [v for v in other.values if key(v) not in known]
        self.required = self.required and other.required
        # The values may come from different libraries, with their own conditions
        if other.depends != self.depends:
            self.required = False
        self.description = self.description or other.description


class Definition:
    """The inputs and blocks allowed in a block, from one or more sources."""

    def __init__(self, title):
        self.title = title
        self.inputs = {}
        self.blocks = {}
        self.depends = []

    def add(self, data):
        for item in data["inputs"]:
            new = SingleInput(item)
            if key(new.tag) in self.inputs:
                self.inputs[key(new.tag)].merge(new)
            else:
                self.inputs[key(new.tag)] = new
        for item in data["blocks"]:
            self.blocks.setdefault(key(item["title"]), Definition(item["title"])).add(item)
        return self

    def combine(self, other):
        """This definition with the inputs of another one added to it."""
        result = Definition(self.title)
        for source in (self, other):
            for name, single in source.inputs.items():
                result.inputs.setdefault(name, single)
            for name, block in source.blocks.items():
                result.blocks[name] = (result.blocks[name].combine(block)
                                       if name in result.blocks else block)
        return result


class Schema:
    def __init__(self, folder, application=None):
        """The definitions of all the applications, or of a single one."""
        self.folder = folder
        self.by_application = {}
        self.library_names = {name: set() for name in LIBRARY_BLOCKS}
        self.libraries = {name: {} for name in LIBRARY_BLOCKS}
        self.top = {}           # blocks at the top of a file, from all applications
        self.applications = set()
        for path in sorted(Path(folder).glob("*.json")):
            for section in json.loads(path.read_text(encoding="utf-8"))["sections"]:
                if section["kind"] == "application":
                    self.applications.add(section["library"])
                    if application not in (None, section["library"]):
                        continue
                for block in section["blocks"]:
                    correct(section, block, application)
                    self.add(section, block)
        for name, (holder, tag, text) in {
                "geometry": ("geometry definition", "simulation geometry",
                             "The name of the geometry used in the simulation."),
                "source": ("source definition", "simulation source",
                           "The name of the source used in the simulation."),
                "ausgabobject": ("ausgab object definition", None, None)}.items():
            data = {"title": holder, "inputs": [], "blocks": []}
            if tag:
                data["inputs"].append({"tag": tag, "required": False, "values": [],
                                       "depends": [], "description": text})
            self.top.setdefault(key(holder), Definition(holder)).add(data)
        # A file to include in a geometry can have these at the top
        for data in geometry_blocks(application):
            self.top.setdefault(key(data["title"]), Definition(data["title"])).add(data)
        self.any_library = {}
        self.combined = {}
        for name, libraries in self.libraries.items():
            union = Definition(name)
            for definition in libraries.values():
                union = union.combine(definition)
            # Without a library, the values and the required inputs are not
            # known. Shapes do not need one: "type" is enough.
            for tag, single in union.inputs.items():
                union.inputs[tag] = single = copy(single)
                single.required = tag == "library" and name != "shape"
                single.depends = []
                single.values = sorted(self.library_names[name]) if tag == "library" else []
            self.any_library[name] = union

    def for_application(self, name):
        """The definitions of a single application, or None if it has none."""
        found = [a for a in self.applications if key(a) == key(name)]
        if not found:
            return None
        if found[0] not in self.by_application:
            self.by_application[found[0]] = Schema(self.folder, found[0])
        return self.by_application[found[0]]

    def add(self, section, block):
        title = key(block["title"])
        if section["kind"] == "library":
            names = [v for i in block["inputs"] if key(i["tag"]) == "library" for v in i["values"]]
            self.library_names[title].update(names)
            for name in names:
                self.libraries[title].setdefault(key(name), Definition(block["title"])).add(block)
            return
        self.top.setdefault(title, Definition(block["title"])).add(block)

    def definition(self, block):
        """The definition that applies to a block, or None if there is none."""
        block = block.context()
        if not hasattr(block, "definition"):
            block.definition = self.find_definition(block)
        return block.definition

    def find_definition(self, block):
        if not block.parent:
            return None
        parent = block.parent.context()
        title = key(block.title)
        local = None
        if parent.parent:
            outer = self.definition(parent)
            if outer:
                local = outer.blocks.get(title)
                if not local and title in ("sourceshape", "targetshape"):
                    local = outer.blocks.get("shape")
                if not local and key(parent.title) == "mediadefinition":
                    local = outer.blocks.get("mymediumname")
            # What egs_glib includes from a file can also be written in place
            if not local and title == "geometrydefinition":
                local = self.top[title]
        else:
            local = self.top.get(title)
        kind = "shape" if title in ("sourceshape", "targetshape") else title
        if kind not in LIBRARY_BLOCKS:
            return local
        library = block.get("library")
        found = library and self.libraries[kind].get(key(library.value))
        if not found:
            if library:
                return None     # a library without definitions
            # A file to include can have this block at the top. A definition for
            # the top only has the inputs that an application adds.
            found = (local if parent.parent else None) or self.any_library[kind]
        if not local:
            return found
        pair = (id(found), id(local))
        if pair not in self.combined:
            self.combined[pair] = found.combine(local)
        return self.combined[pair]

    def allowed_blocks(self, block):
        """The titles of the blocks that can be in a block: title -> definition."""
        block = block.context()
        if not block.parent:
            return dict(self.top)
        definition = self.definition(block)
        allowed = dict(definition.blocks) if definition else {}
        for name, holder in LIBRARY_BLOCKS.items():
            if holder and key(block.title) == holder:
                allowed[name] = self.any_library[name]
        return allowed


def satisfied(depends, block):
    """Whether the conditions of an input hold. Like egs_editor: the values
    for the same input are alternatives, the other conditions must all hold."""
    groups = {}
    for condition in depends:
        if "block" in condition:
            present = any(key(b.title) == key(condition["block"]) for b in block.all_blocks())
            if present == condition["not"]:
                return False
            continue
        single = block.get(condition["input"])
        if condition["not"]:
            holds = single is None
        else:
            holds = single is not None and (not condition["value"]
                                            or key(single.value) == key(condition["value"]))
        groups.setdefault(key(condition["input"]), []).append(holds)
    return all(any(group) for group in groups.values())
