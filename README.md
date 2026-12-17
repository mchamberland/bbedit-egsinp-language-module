# bbedit-egsinp-language-module

A BBEdit codeless language module for EGSnrc input files (`.egsinp`, `.geom`, `.shape` and `.source`).

- Colors block delimiters, input names, comments (`#`, `!`, `//` and `/* */`) and the names of the egs++ libraries and object types.
- Folds input blocks, at any nesting level and with any indentation.
- Lists the blocks in the function menu, with the value of their `name` input if they have one.

## Install

Copy `egsinp.plist` to `~/Library/Application Support/BBEdit/Language Modules/`, replacing any earlier version, then quit and reopen BBEdit.

## How it is made

Do not edit `egsinp.plist`: it is generated from the input definitions that egs++ and its applications provide for the `egs_editor`.

1. `tools/build_schema.sh` exports the definitions of an EGSnrc tree as JSON, in `schema/`. It needs macOS, `g++-14` (or set `CXX`) and a configured tree with `libegspp` built.
2. `tools/make_module.py` writes `egsinp.plist` from all the files in `schema/`.

The first line of each schema file says which commits it comes from:

- `schema/clrp.json`: CLRP fork of EGSnrc, and egs_brachy
- `schema/nrc.json`: NRC EGSnrc

The schema files have the descriptions, allowed values and dependencies of the inputs too. The module does not use them, but a language server could.
