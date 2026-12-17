"""Suggest the blocks, inputs and values that can be at a position."""
import re

from egsinp_checks import REFERENCES, defined_names
from egsinp_corrections import OPEN_VALUES
from egsinp_format import uses_tabs
from egsinp_parser import header_application, key, parse, strip_comments
from egsinp_schema import LOOP_INPUTS, satisfied

# CompletionItemKind of the language server protocol
VALUE, PROPERTY, MODULE, REFERENCE = 12, 10, 9, 18

REPEATED = {"setlabel", "setmedium", "setgeometry", "includefile", "loopvariable",
            "phantomfile", "scalexcc", "scalebc"}


def innermost(block, offset):
    for child in block.blocks:
        if child.start_end <= offset <= child.stop:
            return innermost(child, offset)
    return block


def complete(text, offset, schema):
    """A list of (label, new text, start, kind, detail, documentation, rank).
    The new text replaces the text from start to the offset. In the text of a
    block, $0 is where the cursor goes."""
    line_start = text.rfind("\n", 0, offset) + 1
    line_end = text.find("\n", offset)
    line_end = len(text) if line_end < 0 else line_end
    prefix = text[line_start:offset]
    header = header_application(text)
    if header and header[1] <= offset <= header[2]:
        return [(name, name, header[1], VALUE, "application", "", 0)
                for name in sorted(schema.applications)]
    # In a comment, the position is blank after comments are removed
    marked = text[:offset] + "\x00" + text[offset:]
    if strip_comments(marked)[offset] != "\x00":
        return []
    # An unfinished line could change the structure of the rest of the file
    document = parse(text[:line_start] + " " * (line_end - line_start) + text[line_end:])
    block = innermost(document.root, offset)
    indent = re.match(r"[ \t]*", prefix).group()
    unit = "\t" if uses_tabs(text, False) else "    "
    start = line_start + len(indent)

    if "=" in prefix:
        return values(document, block, prefix, line_start, schema)
    items = []
    if re.match(r"[ \t]*:[ \t]*stop\b", prefix, re.I):
        if block.parent:
            items.append((f":stop {block.title}:", f":stop {block.title}:", start, MODULE, "", "", 0))
        return items
    for definition in schema.allowed_blocks(block).values():
        title = definition.title
        if key(title) == "mymediumname":
            continue
        items.append((f":start {title}:",
                      f":start {title}:\n{indent}{unit}$0\n{indent}:stop {title}:",
                      start, MODULE, "block", "", 2))
    if prefix.strip().startswith(":"):
        return items
    definition = schema.definition(block)
    for single in definition.inputs.values() if definition else ():
        if block.get(single.tag) and key(single.tag) not in REPEATED:
            continue
        if not satisfied(single.depends, block):
            continue
        items.append((single.tag, f"{single.tag} = ", start, PROPERTY,
                      "required" if single.required else "", single.description,
                      0 if single.required else 1))
    if block.is_loop():
        for tag in ("loop count", "loop variable"):
            if key(tag) in LOOP_INPUTS:
                items.append((tag, f"{tag} = ", start, PROPERTY, "", "", 1))
    if block.parent:
        items.append(("include file", "include file = ", start, PROPERTY, "",
                      "The path to a file. Its contents replace this input.", 3))
    return items


def values(document, block, prefix, line_start, schema):
    tag, _, value = prefix.partition("=")
    value_start = line_start + len(tag) + 1 + len(value) - len(value.lstrip())
    for kind, tags in REFERENCES.items():
        if key(tag) in tags:
            word = re.search(r"[^\s,]*\Z", prefix)
            names = dict.fromkeys(defined_names(document)[kind])
            return [(n, n, line_start + word.start(), REFERENCE, kind, "", 0) for n in names]
    definition = schema.definition(block)
    single = definition and definition.inputs.get(key(tag))
    if not single:
        return []
    return [(v, v, value_start, VALUE, "", "", i) for i, v in enumerate(single.values)]


def describe(text, offset, schema):
    """What is known about the input at a position: (start, end, text), or None."""
    document = parse(text)
    block = innermost(document.root, offset)
    for single in block.inputs:
        if not single.start <= offset <= single.value_end:
            continue
        definition = schema.definition(block)
        known = definition and definition.inputs.get(key(single.tag))
        if not known:
            return None
        lines = [known.tag + (" (required)" if known.required else ""), known.description]
        if known.values:
            name = "Examples" if key(known.tag) in OPEN_VALUES else "Values"
            lines.append(f"{name}: " + ", ".join(known.values))
        return single.start, single.end, "\n\n".join(line for line in lines if line)
    return None
