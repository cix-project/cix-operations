#!/bin/bash
# Run only beneath the caller's resource monitor and one-CPU affinity.
set -euo pipefail
: "${CIX_STREAM_PREFIX:?verified installed prefix required}"
: "${CIX_STREAM_WORK:?absolute issue-owned work directory required}"
export GOTOOLCHAIN=local CGO_ENABLED=1 GOPROXY=off GOSUMDB=off
export GOCACHE="$CIX_STREAM_WORK/gocache" GOMODCACHE="$CIX_STREAM_WORK/gomodcache" GOTMPDIR="$CIX_STREAM_WORK/tmp"
export GOMAXPROCS=1 GOFLAGS='-p=1' OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
export CC=/usr/bin/x86_64-linux-gnu-gcc-13 PKG_CONFIG=/usr/bin/pkgconf
export PKG_CONFIG_LIBDIR="$CIX_STREAM_PREFIX/lib/pkgconfig:/usr/lib/x86_64-linux-gnu/pkgconfig" PKG_CONFIG_PATH=
export CGO_CFLAGS="-I$CIX_STREAM_PREFIX/include"
export CGO_LDFLAGS="$CIX_STREAM_PREFIX/lib/libcix_native.so -Wl,-rpath,$CIX_STREAM_PREFIX/lib"
export LD_LIBRARY_PATH="$CIX_STREAM_PREFIX/lib"
mkdir -p "$GOCACHE" "$GOMODCACHE" "$GOTMPDIR" "$CIX_STREAM_WORK/fixtures"
cat /proc/self/cgroup
rg 'Cpus_allowed_list|Threads' /proc/self/status
/bin/go version
"$CC" --version
"$PKG_CONFIG" --version
"$PKG_CONFIG" --variable=prefix cix-native
"$PKG_CONFIG" --cflags --libs cix-native
"$CC" -print-prog-name=cc1
"$CC" -print-prog-name=collect2
"$CC" -print-prog-name=as
"$CC" -print-prog-name=ld
for tool in cc1 collect2 as ld; do
 path=$("$CC" -print-prog-name="$tool")
 if [[ $path != /* ]]; then path=$(command -v "$path"); fi
 readlink -f "$path"
 sha256sum "$path"
done
# Include search and actual public headers, then actual link inputs.
"$CC" -E -H -I"$CIX_STREAM_PREFIX/include" cdecode/main.c -o "$CIX_STREAM_WORK/decoder.i"
"$CC" -v -std=c11 -Wall -Wextra -I"$CIX_STREAM_PREFIX/include" cdecode/main.c "$CIX_STREAM_PREFIX/lib/libcix_native.so" -Wl,-t,-rpath,"$CIX_STREAM_PREFIX/lib" -o "$CIX_STREAM_WORK/cdecode"
/bin/go build -x -work -o "$CIX_STREAM_WORK/goencode" .
ldd "$CIX_STREAM_WORK/goencode"
ldd "$CIX_STREAM_WORK/cdecode"
LD_DEBUG=libs "$CIX_STREAM_WORK/goencode" "$CIX_STREAM_WORK/fixtures" > "$CIX_STREAM_WORK/go-progress.log" 2> "$CIX_STREAM_WORK/go-loaded.log"
for name in fragmented-binary empty unrelated reset; do
 LD_DEBUG=libs "$CIX_STREAM_WORK/cdecode" "$CIX_STREAM_WORK/fixtures/$name.cixg" "$CIX_STREAM_WORK/fixtures/$name.raw" "$CIX_STREAM_WORK/fixtures/$name.restored" > "$CIX_STREAM_WORK/$name-c-progress.log" 2> "$CIX_STREAM_WORK/$name-c-loaded.log"
 cmp "$CIX_STREAM_WORK/fixtures/$name.raw" "$CIX_STREAM_WORK/fixtures/$name.restored"
 sha256sum "$CIX_STREAM_WORK/fixtures/$name.raw" "$CIX_STREAM_WORK/fixtures/$name.restored" "$CIX_STREAM_WORK/fixtures/$name.cixg"
done
