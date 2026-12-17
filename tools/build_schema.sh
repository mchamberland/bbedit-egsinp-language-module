#!/bin/bash
# Export the egs_editor input definitions of an EGSnrc tree as JSON.
#
#   tools/build_schema.sh HEN_HOUSE CONFIG LABEL [EXTRA.cpp ...] > schema/NAME.json
#
# HEN_HOUSE must be configured as CONFIG, with libegspp built. Extra sources,
# such as egs_brachy and its eb_iaeaphsp_source, are given as paths to the main
# source file of each one.
#
# The libraries of the build are not used. The sources that have definitions
# are compiled again, in a temporary folder, for two reasons:
#  - setBaseGeometryInputs() and similar functions in the egs++ headers are
#    inline but use a static variable. In a library linked to another one, the
#    copy of the other library can run, and the definitions are then wrong or
#    the program crashes. Here they are made static.
#  - applications need no Fortran code: symbols that are not defined are
#    replaced by stubs, as only the functions returning definitions are called.
set -euo pipefail
[ $# -ge 3 ] || { sed -n '2,8p' "$0" >&2; exit 1; }
hen=$(cd "$1" && pwd); config=$2; label=$3; shift 3
tools=$(cd "$(dirname "$0")" && pwd)
cxx=${CXX:-g++-14}
egspp=$hen/egs++/dso/$config/libegspp.dylib
[ -f "$egspp" ] || { echo "not found: $egspp" >&2; exit 1; }
tmp=$(mktemp -d); trap 'rm -rf "${tmp:?}"' EXIT
mkdir "$tmp/inc" "$tmp/plugins"

cp "$hen"/egs++/*.h "$tmp/inc/"
sed -i '' -E 's/^inline void (setBase[A-Za-z]*Inputs|setShapeInputs)/static void \1/' "$tmp"/inc/*.h

export cxx tmp egspp
export flags="-O0 -std=c++14 -w -DOSX -DEXPLICIT_XYZ -DBUILD_APP_LIB -include cstring"
# As in the Makefile of egs_autoenvelope, which has more inputs with Sobol
if [ -f "$hen/egs++/geometry/egs_autoenvelope/egs_sobol.cpp" ]; then
    flags="$flags -DHAS_SOBOL"
fi
export includes="$hen/egs++ $hen/lib/$config $hen/cutils $hen/interface $hen/iaea_phsp $hen/egs++/geometry $hen/egs++/geometry/egs_mesh $hen/egs++/geometry/egs_autoenvelope $hen/egs++/geometry/egs_glib"
compile() {
    local name inc=(-I. -I"$tmp/inc") i
    name=$(basename "$1" .cpp)
    for i in $includes; do inc+=(-I"$i"); done
    cd "$(dirname "$1")"
    $cxx $flags "${inc[@]}" -bundle -undefined dynamic_lookup "$1" -o "$tmp/plugins/lib$name.so" "$egspp" \
        || { echo "cannot compile $1" >&2; return 1; }
}
export -f compile
{
    grep -lE 'getInputs\(\)' "$hen"/egs++/{geometry,sources,shapes,ausgab_objects}/*/*.cpp
    grep -l 'getAppSpecificInputs' "$hen"/user_codes/*/*.cpp
    for app in "$@"; do echo "$(cd "$(dirname "$app")" && pwd)/$(basename "$app")"; done
} | tr '\n' '\0' | xargs -0 -P8 -I{} bash -c 'compile "$1"' _ {}

{
    printf '.data\n.p2align 4\n'
    nm -mu "$tmp"/plugins/*.so | grep 'dynamically looked up' | sed -E 's/.*external ([^ ]+) .*/\1/' \
        | sort -u | sed -E 's/(.*)/.globl "\1"\n"\1":/'
    printf '.zero 65536\n'
} > "$tmp/stub.s"
$cxx -dynamiclib "$tmp/stub.s" -o "$tmp/libstub.dylib"
$cxx -O0 -std=c++14 -I"$tmp/inc" -I"$hen/lib/$config" "$tools/export_schema.cpp" "$egspp" \
    -Wl,-needed_library,"$tmp/libstub.dylib" -o "$tmp/export_schema"
"$tmp/export_schema" "$label" "$tmp"/plugins/*.so
