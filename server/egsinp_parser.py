"""Parse EGSnrc input files, keeping the position of everything.

Follows EGS_InputPrivate in egs_input.cpp: names are compared ignoring case and
white space, and an input continues on the next line after a comma or backslash.
"""
import re
from dataclasses import dataclass, field

DELIMITER = re.compile(r":\s*(start|stop)\b[ \t]*([^:\n]*)(:?)", re.I)
LINE_COMMENT = re.compile(r"(?:#|!|//)[^\n]*")
BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.S)


def key(name):
    return re.sub(r"\s+", "", name).lower()


def blank(match):
    return re.sub(r"[^\n]", " ", match.group())


def strip_comments(text):
    """Replace comments by spaces, so that positions stay the same."""
    return BLOCK_COMMENT.sub(blank, LINE_COMMENT.sub(blank, text))


@dataclass
class Input:
    tag: str
    value: str
    start: int              # of the tag
    end: int                # of the tag
    value_start: int
    value_end: int

    def words(self):
        """The words of the value, with their positions."""
        return [(m.group(), self.value_start + m.start(), self.value_start + m.end())
                for m in re.finditer(r"[^\s,\\]+", self.value)]


@dataclass
class Block:
    title: str
    start: int = 0          # of the start delimiter
    start_end: int = 0
    stop: int = 0           # of the stop delimiter, or where the block ends without one
    end: int = 0
    closed: bool = False
    parent: "Block" = None
    inputs: list = field(default_factory=list)
    blocks: list = field(default_factory=list)

    def walk(self):
        yield self
        for block in self.blocks:
            yield from block.walk()

    def is_loop(self):
        return key(self.title) == "inputloop"

    def context(self):
        """The block that the contents of an input loop end up in."""
        block = self
        while block.parent and block.is_loop():
            block = block.parent
        return block

    def all_inputs(self):
        """The inputs, with the ones of the input loops inside this block."""
        yield from self.inputs
        for block in self.blocks:
            if block.is_loop():
                yield from block.all_inputs()

    def all_blocks(self):
        for block in self.blocks:
            if block.is_loop():
                yield from block.all_blocks()
            else:
                yield block

    def get(self, tag):
        found = [i for i in self.all_inputs() if key(i.tag) == key(tag)]
        return found[0] if found else None


@dataclass
class Document:
    root: Block
    clean: str              # the text without comments
    problems: list          # (start, end, severity, message)


APPLICATION = re.compile(r"^[ \t#!/*]*application[ \t]*[:=][ \t]*([\w+.-]*)[ \t*/]*$", re.I | re.M)


def header_application(text):
    """The application named in the comments at the top of a file, such as
    "# application: egs_brachy": (name, start, end), or None."""
    clean = strip_comments(text)
    match = APPLICATION.search(text[:len(clean) - len(clean.lstrip())])
    return (match.group(1), match.start(1), match.end(1)) if match else None


def parse(text):
    clean = strip_comments(text)
    root = Block("", end=len(clean), stop=len(clean), closed=True)
    problems = []
    current = root
    position = 0
    for match in DELIMITER.finditer(clean):
        add_inputs(clean, position, match.start(), current)
        position = match.end()
        title = match.group(2).strip()
        if not match.group(3):
            problems.append((match.start(), match.start() + len(match.group().rstrip()),
                             "warning", "Missing ':' at the end of the delimiter"))
        if match.group(1).lower() == "start":
            block = Block(title, match.start(), match.end(), parent=current)
            current.blocks.append(block)
            current = block
            continue
        # Close the innermost block with this title, and the ones left open in it
        block = current
        while block.parent and key(block.title) != key(title):
            block = block.parent
        if not block.parent:
            problems.append((match.start(), match.end(), "error",
                             f"No open block to stop: '{title}'"))
            continue
        while current is not block:
            current.stop = current.end = match.start()
            current = current.parent
        block.stop, block.end, block.closed = match.start(), match.end(), True
        current = block.parent
    add_inputs(clean, position, len(clean), current)
    while current.parent:
        current.stop = current.end = len(clean)
        current = current.parent
    for block in root.walk():
        if not block.closed:
            problems.append((block.start, block.start_end, "error",
                             f"Missing ':stop {block.title}:'"))
    return Document(root, clean, problems)


def add_inputs(clean, start, end, block):
    position = start
    while position < end:
        line_end = clean.find("\n", position, end)
        line_end = end if line_end < 0 else line_end
        equals = clean.find("=", position, line_end)
        if equals < 0:
            position = line_end + 1
            continue
        while line_end < end and clean[equals + 1:line_end].rstrip()[-1:] in (",", "\\"):
            following = clean.find("\n", line_end + 1, end)
            line_end = end if following < 0 else following
        tag = clean[position:equals]
        tag_start = position + len(tag) - len(tag.lstrip())
        value = clean[equals + 1:line_end]
        value_start = equals + 1 + len(value) - len(value.lstrip())
        if tag.strip():
            block.inputs.append(Input(tag.strip(), value.strip(), tag_start,
                                      tag_start + len(tag.strip()), value_start,
                                      value_start + len(value.strip())))
        position = line_end + 1
