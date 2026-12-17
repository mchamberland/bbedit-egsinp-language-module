"""Find the problems in an input file."""
import os
import re
from difflib import get_close_matches

from egsinp_corrections import KNOWN_BLOCKS, OPEN_VALUES, OTHER_FORMATS
from egsinp_parser import header_application, key, parse
from egsinp_schema import LIBRARY_BLOCKS, LOOP_INPUTS, satisfied

# Inputs whose value is the name of other objects: all the words, or the last one
REFERENCES = {
    "geometry": {
        "simulationgeometry": "all", "basegeometry": "all", "inscribedgeometries": "all",
        "inscribedgeometryname": "all", "geometries": "all", "mygeometry": "all",
        "sourcegeometries": "all", "phantomgeometries": "all", "subgeometry": "all",
        "sourceenvelopegeometry": "all", "setgeometry": "last",
    },
    "source": {"simulationsource": "all", "basesource": "all", "sourcenames": "all"},
}


def references(document):
    """The names used in inputs: (kind, name, start, end)."""
    for block in document.root.walk():
        for single in block.inputs:
            for kind, tags in REFERENCES.items():
                which = tags.get(key(single.tag))
                words = single.words()
                if which and "$(" not in single.value:
                    for word, start, end in words if which == "all" else words[-1:]:
                        yield kind, word, start, end


def defined_names(document):
    """The names of the objects defined in a file, by kind. They can come from
    an input loop, and then contain variables."""
    names = {kind: [] for kind in REFERENCES}
    for block in document.root.walk():
        single = block.get("name")
        if key(block.title) in names and single:
            names[key(block.title)].append(single.value)
    return names


def pattern(name):
    """Pattern for a name with loop variables, such as seed_$(i)."""
    return re.compile(".*".join(re.escape(p) for p in re.split(r"\$\([^)]*\)", name)) + r"\Z")


def included_names(document, folder, seen):
    """Names defined in included files, or None if a file cannot be read."""
    names = {kind: [] for kind in REFERENCES}
    for block in document.root.walk():
        for single in block.inputs:
            if key(single.tag) != "includefile":
                continue
            path = re.sub(r"\$\((\w+)\)", r"${\1}", single.value)
            path = os.path.expanduser(os.path.expandvars(path))
            path = os.path.realpath(os.path.join(folder, path))
            if path in seen:
                continue
            try:
                with open(path, encoding="utf-8", errors="replace") as f:
                    other = parse(f.read())
            except OSError:
                return None
            nested = included_names(other, folder, seen | {path})
            if nested is None:
                return None
            own = defined_names(other)
            for kind in names:
                names[kind] += own[kind] + nested[kind]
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
        included = included_names(document, folder, frozenset())
        if included is not None:
            own = defined_names(document)
            for kind, name, start, end in references(document):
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
