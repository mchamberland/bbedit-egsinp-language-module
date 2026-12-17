"""Find and rename the geometries and sources of a file, and list its blocks."""
import re

from egsinp_checks import (definitions, include_path, included_documents, pattern,
                           references)
from egsinp_parser import key, parse


class RenameError(Exception):
    """A name that cannot be changed, with the reason."""


def name_at(document, offset):
    """The name at a position: (kind, name, start, end), or None."""
    for found in (*definitions(document), *references(document)):
        if found[2] <= offset <= found[3]:
            return found
    return None


def find_definitions(text, offset, folder):
    """Where the name at a position is defined, also in included files, or the
    file that is included there: a list of (path, text, start, end). The path
    and text are None for the file itself."""
    document = parse(text)
    for block in document.root.walk():
        for single in block.inputs:
            if key(single.tag) == "includefile" and single.start <= offset <= single.value_end:
                return [(include_path(single.value, folder), "", 0, 0)]
    found = name_at(document, offset)
    if not found:
        return []
    kind, name = found[:2]

    def matching(other, exact):
        return [(start, end) for k, n, start, end in definitions(other)
                if k == kind and (n == name if exact else pattern(n).match(name))]

    files = [(None, None, document)]
    files += [f for f in included_documents(document, folder) if f[2] is not None]
    for exact in (True, False):
        places = [(path, content, *place) for path, content, other in files
                  for place in matching(other, exact)]
        if places:
            return places
    return []


def find_references(text, offset, with_definition=True):
    """Where the name at a position is used in the file: a list of (start, end)."""
    document = parse(text)
    found = name_at(document, offset)
    if not found:
        return []
    places = [*definitions(document)] if with_definition else []
    places += references(document)
    return sorted({place[2:] for place in places if place[:2] == found[:2]})


def renameable(text, offset):
    """The name at a position, if it can be changed: (name, start, end)."""
    document = parse(text)
    found = name_at(document, offset)
    if not found:
        raise RenameError("There is no geometry or source name here")
    kind, name, start, end = found
    if "$(" in name:
        raise RenameError("A name with loop variables cannot be renamed")
    if not any(d[:2] == (kind, name) for d in definitions(document)):
        raise RenameError(f"The {kind} '{name}' is not defined in this file")
    return name, start, end


def rename(text, offset, new):
    """The places to change to the new name: a list of (start, end)."""
    name, _, _ = renameable(text, offset)
    new = new.strip()
    if not new or re.search(r"[\s,=:#!\\]|//|/\*|\$\(", new):
        raise RenameError("A name cannot be empty, or contain spaces or any of , = : # ! \\ // $(")
    document = parse(text)
    kind = name_at(document, offset)[0]
    # A name that is only a loop variable could be anything, so it is left out
    taken = [d[1] for d in definitions(document)
             if d[0] == kind and re.sub(r"\$\([^)]*\)", "", d[1])]
    if new != name and any(pattern(other).match(new) for other in taken):
        raise RenameError(f"There is already a {kind} named '{new}'")
    return find_references(text, offset)


def symbols(text):
    """The blocks of a file: a list of (name, title, start, end, start of the
    selection, end of the selection, children)."""
    def outline(block):
        result = []
        for child in block.blocks:
            single = child.get("name")
            named = single and single.value and child.start <= single.start
            result.append((single.value if named else child.title, child.title,
                           child.start, child.end, child.start, child.start_end,
                           outline(child)))
        return result
    return outline(parse(text).root)
