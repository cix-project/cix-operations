# Independent Node → public C ABI consumer (CIX-254 / RC36)

This bounded consumer loads one explicitly supplied absolute `.node` path. It
encodes deterministic 32 KiB binary data covering all byte values and empty
Buffers, three times on each of two Contexts. It checks unchanged inputs,
double disposal and rejected binary/empty encode after disposal. Each archive
is restored and byte-compared by a separate public C ABI process (`cdecode.c`).
No Node decode result substitutes for that independent restoration.

Build the existing addon with its unchanged `../CMakeLists.txt`, supplying
absolute `CIX_SDK_INCLUDE_DIR`, `CIX_SDK_LIBRARY` and `NODE_API_INCLUDE_DIR`.
Use `cmake --build BUILD --parallel 1`. Build `cdecode.c` with the installed
`cix.h` and exact shared library, with an explicit runtime search path to its
directory. Run `node main.cjs /absolute/BUILD/cix_node.node /absolute/NEW_FIXTURES`.
For every `*.cix`, run `cdecode ARCHIVE MATCHING.input` and require exit zero.
Output directories must be fresh; existing fixtures are never reused.

The decoder follows the read-only accepted CIX-251 public ABI oracle, including
the NULL/zero output contract. Its inputs and restoration are capped at 1 MiB,
with one worker and 64 MiB context memory limit. These API bounds do not replace
aggregate resource monitoring. Capture commands, hashes, actual loader maps,
source identity and measured resources in private issue evidence.

This qualifies only this Node-to-C slice on the stated native Linux host and
accepted staged library. It does not qualify TypeScript, receiver/stream
contracts, other languages, the full engine, or a library rebuilt from current
main. Parent RC36 broader criteria remain open. Quinn reviews the frozen
candidate; Morgan owns publication, integration and durable evidence custody.
