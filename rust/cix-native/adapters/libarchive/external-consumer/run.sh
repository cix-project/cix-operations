#!/bin/bash
set -euo pipefail
: "${CIX_RC27_WORK:?fresh absolute work root}"
: "${CIX_RC27_CLI:?pinned absolute integrated launcher}"
: "${CIX_RC27_DEV:?qualified private dev prefix}"
case "$CIX_RC27_WORK" in /*) ;; *) exit 64;; esac
mkdir "$CIX_RC27_WORK"
here=$(cd -- "$(dirname -- "$0")" && pwd)
/usr/bin/x86_64-linux-gnu-gcc-13 -std=c11 -Wall -Wextra -Werror -I"$CIX_RC27_DEV/usr/include" "$here/fixture.c" "$CIX_RC27_DEV/usr/lib/x86_64-linux-gnu/libarchive.so" -o "$CIX_RC27_WORK/fixture"
"$CIX_RC27_WORK/fixture" create "$here/launcher-filter.sh" "$CIX_RC27_CLI" "$CIX_RC27_WORK/own.tar.cix" ignored
"$CIX_RC27_WORK/fixture" extract "$here/launcher-filter.sh" "$CIX_RC27_CLI" "$CIX_RC27_WORK/own.tar.cix" "$CIX_RC27_WORK/restored.bin"
/usr/bin/python3 - "$CIX_RC27_WORK/expected.bin" <<'DATA'
import sys
open(sys.argv[1],'xb').write(bytes(range(256))*4)
DATA
cmp "$CIX_RC27_WORK/expected.bin" "$CIX_RC27_WORK/restored.bin"
sha256sum "$CIX_RC27_WORK/expected.bin" "$CIX_RC27_WORK/restored.bin" "$CIX_RC27_WORK/own.tar.cix"
head -c 16 "$CIX_RC27_WORK/own.tar.cix" > "$CIX_RC27_WORK/truncated.cix"
if "$CIX_RC27_WORK/fixture" extract "$here/launcher-filter.sh" "$CIX_RC27_CLI" "$CIX_RC27_WORK/truncated.cix" "$CIX_RC27_WORK/negative.bin" >"$CIX_RC27_WORK/negative.stdout" 2>"$CIX_RC27_WORK/negative.stderr"; then exit 1; fi
[ ! -e "$CIX_RC27_WORK/negative.bin" ] && [ ! -e "$CIX_RC27_WORK/negative.bin.partial" ]
head -c 4096 "$CIX_RC27_WORK/negative.stderr"
printf '%s\n' 'PASS independent libarchive binary+empty and failed-filter nonpublication'
