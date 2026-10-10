# Private installed Go module and native SDK consumer

This optional Linux recipe installs the unchanged qualified `cix.go` and
`go.mod` into `share/cix/go/native`, the chosen `libcix_native.so` into `lib`,
matched public headers into `include` and `cix-native.pc` into `lib/pkgconfig`.
The CMake option `CIX_GO_INSTALL_PACKAGE` defaults to OFF. Enable it explicitly
with absolute `CIX_GO_MODULE_SOURCE_DIR`, `CIX_NATIVE_LIBRARY`,
`CIX_NATIVE_INCLUDE_DIR` and a private `CMAKE_INSTALL_PREFIX`; configure then
`cmake --install` that build directory. The recipe does not compile CIX or Go,
fetch dependencies, install globally or change the module's development identity.
Only shared Linux SDK consumers are covered. The selected SDK's qualification,
licences and target support remain those of its exact native artifact.

Create an independent application directory and generate its `go.mod` from
`go.mod.in`, replacing `@CIX_GO_INSTALLED_MODULE_DIR@` with the absolute installed
`share/cix/go/native` path. Copy only this `main.go` into the application. No
replacement may name the live binding source or its parent. Set `PKG_CONFIG_LIBDIR`
to the private installed `lib/pkgconfig` (and unset `PKG_CONFIG_PATH`), then verify
`pkg-config --cflags --libs cix-native`. The pcfiledir-relative prefix derives
installed headers/library paths; its link flags embed that chosen prefix's
runtime library search path. A built application is tied to that prefix and
must be rebuilt if it moves. Do not use `LD_LIBRARY_PATH` to bypass this check.

Use an explicitly qualified local Go toolchain and private empty `GOCACHE`,
`GOMODCACHE`, `GOTMPDIR`, `HOME` and `TMPDIR`, with `GOTOOLCHAIN=local`,
`GOPROXY=off`, `GOSUMDB=off`, `GOENV=off`, `GOWORK=off`, `GOMAXPROCS=1`,
`CGO_ENABLED=1`, an explicit qualified `CC` and `go build -p=1 -work`.
Retain the work directory rather than deleting it to hide resource costs.
Record `go list -m -json all`, dependency directory/source identities,
`go version -m` on the binary, and ELF NEEDED/RUNPATH before execution. The
installation does not imply public module publication or toolchain acquisition.

Run the resulting application with one absolute, absent output directory under
the owner's finite CPU/memory/storage/deadline controls. It checks buffer
roundtrip and lifetime, bounded consumed/produced stream progress, fragmented
binary and empty input, local cancel-next-call, reset, independent handles and
idempotent close. It writes four fresh `.cixg` archives and `.raw` inputs plus
its actual `/proc/self/maps`. Independently run the already-qualified public C
decoder for each archive with expected input and new restored-output paths;
require exact restored bytes. Reconcile exact installed SDK mappings/full
provider hashes, not just substring presence. Source formatting is not runtime
qualification. Cancellation only blocks later wrapper calls, not an in-flight
native call. No full-engine stream, other platform, release or performance claim.
