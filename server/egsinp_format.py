"""Indent the lines of an input file by the depth of their block.

Only the white space at the start of lines changes. Lines that continue an
input move with its first line, to keep columns aligned. Comments at the start
of a line, which are often inputs that are turned off, stay where they are.
"""
import re

from egsinp_parser import BLOCK_COMMENT, DELIMITER, LINE_COMMENT, blank, parse


class FormatError(Exception):
    """A file that cannot be formatted, with the reason."""


def uses_tabs(text, default):
    """Whether the lines of a file are indented with tabs, or the default if
    none is indented."""
    tabs = len(re.findall(r"^\t", text, re.M))
    spaces = len(re.findall(r"^ +\S", text, re.M))
    return tabs > spaces if tabs or spaces else default


def indent(text, unit="    ", tab=4):
    """The changes to make: a list of (start, end, new text)."""
    document = parse(text)
    if any(severity == "error" for _, _, severity, _ in document.problems):
        raise FormatError("The file is not indented, because its blocks are not balanced")
    without_lines = LINE_COMMENT.sub(blank, text)
    inside_comment = [(m.start(), m.end()) for m in BLOCK_COMMENT.finditer(without_lines)]
    delimiters = [(m.start(), m.group(1).lower() == "start")
                  for m in DELIMITER.finditer(document.clean)]
    continued = set()       # starts of the lines that continue an input
    for block in document.root.walk():
        for single in block.inputs:
            for newline in re.finditer("\n", text[single.start:single.value_end]):
                continued.add(single.start + newline.end())
    changes = []
    depth = shift = next_delimiter = next_comment = start = 0
    for line in text.split("\n"):
        end = start + len(line)
        old = re.match(r"[ \t]*", line).group()
        content = document.clean[start:end]
        while next_comment < len(inside_comment) and inside_comment[next_comment][1] <= start:
            next_comment += 1
        in_comment = (next_comment < len(inside_comment)
                      and inside_comment[next_comment][0] < start)
        here = []
        while next_delimiter < len(delimiters) and delimiters[next_delimiter][0] < end:
            here.append(delimiters[next_delimiter][1])
            next_delimiter += 1
        # A line that starts with :stop has the depth of its :start
        closing = bool(here) and not here[0] and re.match(r"\s*:", content)
        width = len(old.expandtabs(tab))
        target = None
        if start in continued:
            target = max(0, width + shift)
        elif line.strip() and not in_comment and (content.strip() or old):
            target = (depth - (1 if closing else 0)) * len(unit.expandtabs(tab))
            if content.strip():
                shift = target - width
        if target is not None and line.strip():
            new = " " * target
            if "\t" in unit:
                new = "\t" * (target // tab) + " " * (target % tab)
            if new != old:
                changes.append((start, start + len(old), new))
        depth += sum(1 if opening else -1 for opening in here)
        start = end + 1
    return changes
