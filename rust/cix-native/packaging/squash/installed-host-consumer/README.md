# Installed QuixDB Squash host consumer

This standalone Linux consumer uses QuixDB Squash 0.8.0 public APIs and the
existing CIX plugin. It does not call the legacy CIX splice export. Build it
against an independently provisioned, content-pinned Squash provider from
`quixdb/squash` commit `713eeca85cccadde39bf57f8b59ea663a085a347`, with its four
exact submodule sources and generated public version header. The revision
environment variable alone is not provenance evidence.

```sh
export PKG_CONFIG_PATH=/absolute/squash-prefix/lib/pkgconfig
cmake -S . -B /absolute/private-build -DCMAKE_C_COMPILER=/usr/bin/gcc
cmake --build /absolute/private-build --parallel 1
# Build the existing packaging/squash/build-plugin.sh with explicit private
# SQUASH_PLUGIN_ROOT, selected CIX_NATIVE_LIBRARY and matching CIX_INCLUDE_DIR.
/absolute/private-build/cix-squash-host-consumer produce /absolute/plugin-root /absolute/fixtures
/absolute/private-build/cix-squash-host-consumer consume /absolute/plugin-root /absolute/fixtures
/absolute/private-build/cix-squash-host-consumer check /absolute/plugin-root
/absolute/private-build/cix-squash-host-consumer missing /absolute/empty-plugin-root
/absolute/private-build/cix-squash-host-consumer missing /absolute/ini-only-plugin-root
```

Create empty private fixture and negative plugin directories before use. Producer
files are exclusive creations; the decoder runs in a fresh host process and
regenerates expected repeated, pseudorandom and patterned 64KiB inputs. No old
archive or accepted contract executable is replayed. Each positive mode reports
actual Linux mappings after loading the host, CIX plugin and sibling native SDK;
qualification must bind those paths and full hashes externally. Standard output
and loader diagnostics must be retained separately.

`check` covers empty/one-byte/random/repeated public buffers, destination capacity,
corruption, truncation, trailing bytes, option metadata/default 6/range 1..9 and
all nine actual option round trips. Default and explicit level 6 archives must
match. The existing plugin source maps levels 1..3 to FAST, 4..7 to DEFAULT and
8..9 to BEST; round trips alone do not identify the archive's internal profile.
It requires NATIVE_STREAMING, absence of CAN_FLUSH and actual host flush refusal,
fragmented public native process/finish in both directions, and public host
splice in both directions through the native stream route. The unregistered
legacy splice symbol is not executed. Two independent contexts in two threads
provide a bounded isolation case, not exhaustive thread-safety qualification.

The maximum-compressed-size callback conservatively returns SIZE_MAX. This
consumer deliberately uses bounded caller buffers rather than treating that
value as an allocation promise. Input totals stay below 1MiB, chunks are at most
64KiB, and persisted fixtures stay below 8MiB. Stream calls have a finite guard;
external qualification must also impose CPU, RAM, swap, time and artifact caps.
No global installation, SquashFS, upstream tests, source migration, activation,
relocation, performance or full platform qualification is implied. Provider
version provenance and this consumer's functional results are separate gates.
