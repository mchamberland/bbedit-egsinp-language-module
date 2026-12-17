# bbedit-egsinp-language-module

BBEdit support for EGSnrc input files (`.egsinp`, `.geom`, `.shape` and `.source`): a codeless language module, and a language server.

The module:

- Colors block delimiters, input names, comments (`#`, `!`, `//` and `/* */`) and the names of the egs++ libraries and object types.
- Folds input blocks, at any nesting level and with any indentation.
- Lists the blocks in the function menu, with the value of their `name` input if they have one.

The server:

- Marks unbalanced blocks, unknown blocks and inputs, missing required inputs, values that are not allowed, and names of geometries and sources that are not defined.
- Completes blocks, inputs, values and the names of geometries and sources. It suggests only what fits: the inputs of the block's `library`, and those whose conditions are met. It leaves out the inputs of other applications if the file [names its application](#the-server), or is in a folder such as `egs_brachy`.
- Describes the input at the cursor.
- Goes to the definition of a geometry or source, also in an included file, or opens the included file.
- Finds and renames a geometry or source in the file. Files that include it, or that it includes, are not changed.
- Lists the blocks of the file as symbols.
- Indents the file, or the selection, by the depth of the blocks. Continued lines move with the first one, and comments at the start of a line stay there. It uses tabs or spaces like the rest of the file.

## Install

Copy `egsinp.plist` to `~/Library/Application Support/BBEdit/Language Modules/`, replacing any earlier version.

For the server, which needs Python 3.8 or later, link it into BBEdit's folder from a clone of this repository:

```
mkdir -p ~/Library/Application\ Support/BBEdit/Language\ Servers
ln -s "$PWD/server/egsinp-ls" ~/Library/Application\ Support/BBEdit/Language\ Servers/
```

Then quit and reopen BBEdit. The module works without the server.

BBEdit 15.5.5 does not show the problems of files in `/tmp`.

## How it is made

Do not edit `egsinp.plist`: it is generated from the input definitions that egs++ and its applications provide for the `egs_editor`.

1. `tools/build_schema.sh` exports the definitions of an EGSnrc tree as JSON, in `schema/`. It needs macOS, `g++-14` (or set `CXX`) and a configured tree with `libegspp` built.
2. `tools/make_module.py` writes `egsinp.plist` from all the files in `schema/`.

The first line of each schema file says which commits it comes from:

- `schema/clrp.json`: CLRP fork of EGSnrc, and egs_brachy
- `schema/nrc.json`: NRC EGSnrc

## The server

`server/egsinp-ls` reads the files in `schema/`, so it follows the definitions too. Where they differ from what the EGSnrc code accepts, `server/egsinp_corrections.py` corrects them.

To check a file for one application, name it in a comment at the top of the file, before the first input:

```
# application: egs_brachy
```

The server then accepts only the inputs of that application, and reports its missing inputs too. Without it, the inputs of all applications are accepted.

It does not check the files of the Mortran user codes, such as `cavrznrc`.

Run the tests with `python3 -m unittest discover tests`.

## License

MIT, see `LICENSE`. The files in `schema/` contain input names and descriptions taken from EGSnrc and egs_brachy, and remain under the licenses of those projects.
