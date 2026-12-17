"""Find the problems in an input file."""
import os
import re
from difflib import get_close_matches

from egsinp_corrections import KNOWN_BLOCKS, OPEN_VALUES, OTHER_FORMATS
from egsinp_parser import header_application, key, parse
from egsinp_schema import LIBRARY_BLOCKS, LOOP_INPUTS, satisfied

# Inputs whose value is the name of other objects: "one" name, which can have
# several words, or a list where "all", the "first" or the "last" word is a name
REFERENCES = {
    "geometry": {
        "simulationgeometry": "one", "basegeometry": "one", "inscribedgeometries": "all",
        "inscribedgeometryname": "one", "geometries": "all", "mygeometry": "one",
        "sourcegeometries": "all", "phantomgeometries": "all", "subgeometry": "one",
        "sourceenvelopegeometry": "one", "setgeometry": "last", "dimensions": "all",
        "geometry": "one", "geometryname": "one", "cavitygeometry": "one",
        "fdgeometry": "one", "defaultfdgeometry": "one", "correlatedgeometries": "all",
        "subgeometries": "all", "excludedgeometries": "all", "repeatedgeometry": "one",
        "childgeometry": "all", "phasespacegeometry": "one", "scoringgeometry": "all",
        "axcalculation": "all", "inscribegeometry": "first", "inscribeinregions": "first",
        "voxelizegeometry": "one", "phantomname": "one", "phantomfile": "first",
        "outputvolumecorrectionfilesforphantoms": "all", "currentresultphantomregion": "first",
    },
    "source": {"simulationsource": "one", "basesource": "one", "sourcename": "one",
               "sourcenames": "all"},
}


def whole_name(single):
    """The value as a single name: a list with (name, start, end), or an empty
    one. EGSnrc joins the words of a name with single spaces."""
    words = single.words()
    return [(" ".join(w[0] for w in words), words[0][1], words[-1][2])] if words else []


def references(document):
    """The names used in inputs: (kind, name, start, end). They can contain
    loop variables."""
    for block in document.root.walk():
        for single in block.inputs:
            for kind, tags in REFERENCES.items():
                which = tags.get(key(single.tag))
                if which:
                    words = single.words()
                    chosen = {"one": whole_name(single), "all": words, "first": words[:1],
                              "last": words[-1:]}[which]
                    for word, start, end in chosen:
                        yield kind, word, start, end


def definitions(document):
    """The names of the objects defined in a file: (kind, name, start, end).
    The ones in an input loop can contain loop variables."""
    for block in document.root.walk():
        single = block.get("name")
        if key(block.title) in REFERENCES and single:
            for name, start, end in whole_name(single):
                yield key(block.title), name, start, end


def defined_names(document):
    names = {kind: [] for kind in REFERENCES}
    for kind, name, _, _ in definitions(document):
        names[kind].append(name)
    return names


def pattern(name):
    """Pattern for a name with loop variables, such as seed_$(i)."""
    return re.compile(".*".join(re.escape(p) for p in re.split(r"\$\([^)]*\)", name)) + r"\Z")


def include_path(value, folder):
    path = re.sub(r"\$\((\w+)\)", r"${\1}", value)
    return os.path.normpath(os.path.join(folder, os.path.expanduser(os.path.expandvars(path))))


def included_documents(document, folder):
    """The files included by a file, directly or not, each of them once:
    (path, text, document). The text and document of a file that cannot be
    read are None."""
    seen = set()

    def walk(current):
        for block in current.root.walk():
            for single in block.inputs:
                if key(single.tag) != "includefile":
                    continue
                path = include_path(single.value, folder)
                if os.path.realpath(path) in seen:
                    continue
                seen.add(os.path.realpath(path))
                try:
                    with open(path, encoding="utf-8", errors="replace") as f:
                        text = f.read()
                except (OSError, ValueError):
                    yield path, None, None
                    continue
                other = parse(text)
                yield path, text, other
                yield from walk(other)

    yield from walk(document)


def included_names(document, folder):
    """Names defined in included files, or None if a file cannot be read."""
    names = {kind: [] for kind in REFERENCES}
    for _, _, other in included_documents(document, folder):
        if other is None:
            return None
        for kind, found in defined_names(other).items():
            names[kind] += found
    return names


def suggestion(name, known):
    close = get_close_matches(key(name), [key(k) for k in known], 1, 0.8)
    match = [k for k in known if close and key(k) == close[0]]
    return f". Closest match: '{match[0]}'" if match else ""


def check(text, schema, folder="."):
    """The problems of an input file: a list of (start, end, severity, message)."""
    document = parse(text)
    problems = list(document.problems)
    if any(key(b.title) in OTHER_FORMATS for b in document.root.blocks):
        return sorted(set(problems))
    header = header_application(text)
    if header and header[0]:
        name, start, end = header
        own = schema.for_application(name)
        if own:
            schema = own
        else:
            problems.append((start, end, "information",
                             f"No definitions for the application '{name}', the inputs of all"
                             " applications are accepted" + suggestion(name, schema.applications)))
    for block in document.root.walk():
        if block.parent:
            check_block(block, schema, problems)
    # A file without this block is a part, to be included in other files
    if any(key(b.title) == "geometrydefinition" and b.get("simulation geometry")
           for b in document.root.blocks):
        included = included_names(document, folder)
        if included is not None:
            own = defined_names(document)
            for kind, name, start, end in references(document):
                if "$(" in name:
                    continue
                known = own[kind] + included[kind]
                if not any(pattern(k).match(name) for k in known):
                    problems.append((start, end, "warning",
                                     f"No {kind} is named '{name}'" + suggestion(name, known)))
    return sorted(set(problems))


def check_block(block, schema, problems):
    def report(start, end, severity, message):
        problems.append((start, end, severity, message))

    if block.is_loop():
        definition = schema.definition(block)
    else:
        parent = block.parent.context()
        definition = schema.definition(block)
        allowed = schema.allowed_blocks(block.parent)
        known = key(block.title) in allowed or key(block.title) in KNOWN_BLOCKS \
            or definition is not None
        if not known and "$(" not in block.title and (
                not parent.parent or schema.definition(parent) is not None):
            where = f" in '{parent.title}'" if parent.parent else ""
            titles = [d.title for d in allowed.values()]
            report(block.start, block.start_end, "warning",
                   f"Unknown block '{block.title}'{where}" + suggestion(block.title, titles))
        kind = key(block.title)
        library = block.get("library")
        if kind in LIBRARY_BLOCKS and library and definition is None \
                and "$(" not in library.value:
            names = schema.library_names[kind]
            report(library.value_start, library.value_end, "information",
                   f"No definitions for the library '{library.value}', its inputs are not checked"
                   + suggestion(library.value, names))
    if definition is None:
        return
    context = block.context()
    for single in block.inputs:
        name = key(single.tag)
        if name == "includefile" or "$(" in single.tag or (block.is_loop() and name in LOOP_INPUTS):
            continue
        known = definition.inputs.get(name)
        if not known:
            report(single.start, single.end, "warning",
                   f"Unknown input '{single.tag}' in '{context.title}'"
                   + suggestion(single.tag, [i.tag for i in definition.inputs.values()]))
            continue
        if known.values and name not in OPEN_VALUES and single.value and "$(" not in single.value \
                and key(single.value) not in {key(v) for v in known.values}:
            report(single.value_start, single.value_end, "warning",
                   f"'{single.value}' is not one of the values of '{known.tag}': "
                   + ", ".join(known.values))
    if block.is_loop() or any(key(i.tag) == "includefile" for i in block.all_inputs()):
        return
    for known in definition.inputs.values():
        if known.required and not block.get(known.tag) and satisfied(known.depends, block):
            report(block.start, block.start_end, "warning",
                   f"Missing input '{known.tag}' in '{block.title}'")
