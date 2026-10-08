# Independent Go consumer and C ABI restoration (CIX-251 / RC36)

This separate standard-library-only Go module imports `example.invalid/cix/native`
through a local replacement. It uses the existing binding unchanged. One Context
encodes and decodes a deterministic 4096-byte binary input and empty input twice,
then checks two successful Close calls and explicit ErrClosed from both Encode
and Decode. A separately compiled C executable uses only public `cix.h` buffer
calls to restore each produced archive and compare every byte with the input.
Both consumers bound outputs to 1 MiB, native memory to 64 MiB and workers to one.
The C comparator rejects files larger than 1 MiB and mismatched expected bytes.

Use an already qualified native library and the genuine `packaging/sdk` CMake
recipe with an explicit `CIX_NATIVE_LIBRARY` and private absolute install prefix.
The recipe generates `cix-native.pc`; no CIX library build is needed. Provide
explicit pkg-config paths for that prefix and its existing system dependencies,
and a runtime library path to that prefix. Keep all caches, temporary files and
outputs under the issue-owned work directory. Example after SDK staging:

```sh
export CGO_ENABLED=1 GOTOOLCHAIN=local GOPROXY=off GOSUMDB=off
export GOMAXPROCS=1 GOFLAGS=-p=1
export GOCACHE="$work/gocache" GOTMPDIR="$work/gotmp" GOMODCACHE="$work/modcache"
export TMPDIR="$work/tmp"
export PKG_CONFIG_PATH="$work/prefix/lib/pkgconfig"
export PKG_CONFIG_LIBDIR="$work/prefix/lib/pkgconfig:/usr/lib/x86_64-linux-gnu/pkgconfig:/usr/share/pkgconfig"
export LD_LIBRARY_PATH="$work/prefix/lib"
# Run from this consumer directory; all work directories must already exist.
go build -o "$work/consumer" .
cc -std=c11 -Wall -Wextra -Werror cdecode/main.c $(pkg-config --cflags --libs cix-native) -o "$work/cdecode"
"$work/consumer" "$work/output"
for name in binary empty binary-repeat empty-repeat; do
  "$work/cdecode" "$work/output/$name.cix" "$work/output/$name.input" || exit 1
done
# Expected rejection verifies comparator failure propagation.
if "$work/cdecode" "$work/output/binary.cix" "$work/output/empty.input"; then exit 1; fi
```

CIX-251 reuses accepted task-6/source-2212daa2 native component provenance; a
consumer build does not establish a current-main-built library. This bounded
Linux/amd64 complete-buffer check makes no stream, cancellation, other-language,
full-engine, release or benchmark claim. Parent CIX-36 remains open for those
other criteria. Independent Quinn acceptance and Morgan integration/custody are
separate from the producer's checks.
