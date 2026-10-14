# CIX GIO GConverter

This installed-SDK adapter implements GIO's `GConverter` interface using the
native CIXG1 incremental API. It works with `GConverterInputStream` and
`GConverterOutputStream`; it does not launch processes or expose full-engine
specialists. GStreamer is a separate, unfinished adapter.

Configure CMake with explicit `CIX_INCLUDE_DIR` and `CIX_NATIVE_LIBRARY` paths
to one installed CIX SDK and with GIO's development package available through
pkg-config. Build and run `ctest --test-dir BUILD --output-on-failure`.
The contract covers empty/nonempty streams, midstream flush, one-byte output
backpressure, nonempty final input, reset, truncation and explicit cancellation.

Encoder flush and end-of-input follow the [GConverter contract](https://docs.gtk.org/gio/method.Converter.convert.html).
The decoder has no flush operation and rejects that request. Each handle uses
independent CIXG1 blocks with the native API's declared memory/output limits;
there is no cross-block history claim. Failed native calls require reset.

`cix_gconverter_cancel` is a thread-safe cancellation flag for the next converter
call. Keep the object alive while setting it. It does not interrupt an in-flight
native codec call, and `reset` clears it. Other converter operations and reset
must be serialized by the caller. GIO streams may buffer writes without
calling the converter, so cancelling a converter does not promise immediate
failure of a buffered host write. A `GCancellable` passed to a host I/O method
has GIO's own I/O cancellation semantics.

Qualification receipts are platform and SDK specific; source availability does
not establish Windows/macOS qualification or GStreamer support.

## G04 decoder FLUSH residual harness

The `cix-gconverter-g04` target uses the independently accepted
`residual_g04.c` (3786 bytes, SHA256
`2f98602d8bf09bbf62fb30674470536eaf1a182a52ff7908f202cbeb17a84002`).
The integrator must supply that exact accepted source beside this recipe.
It uses the same selected SDK include path, native library and GIO dependencies
as `cix-gconverter-contract`. This source recipe is unbuilt and unrun.

After separate build and execution admission, invoke the built executable:

```text
cix-gconverter-g04 <archive-path> <archive-sha256>
```

Qualification requires two genuine retained, decoder-compatible A(P) archive
inputs, each independently pinned by path, byte count, full lowercase 64-hex
SHA256 and custody receipt. Invoke the command separately for each selected
input with its own archive digest. Neither input is supplied here; do not invent,
generate or silently substitute an archive. The six-byte plaintext oracle is
hex `000102ff4142`, SHA256
`5a76e64eeb5e37dd70d2a13b8174a5082a1f6c2bdb6e15f28cfad5daeaa345d2`;
this plaintext digest is not the archive argument.

Each archive must contain 1..65536 bytes. The unchanged harness uses output
capacity 1, memory option 64 MiB, output option 1 MiB, one worker and at most
100000 recovery calls. These are harness bounds, not process/RSS/deadline
controls. It expects decoder FLUSH-only ERROR/NOT_SUPPORTED with zero counts,
then exact recovery on the same decoder without reset, FINISHED, all archive
bytes consumed and the exact six-byte oracle. It publishes no output file.
Exit 0 means those assertions succeeded for the selected input; exit 1 means
failure and exit 2 means wrong argument count. Preserve the actual transcript.

This fixture-dependent target is not registered with CTest. Configure, build,
link, CLI, FLUSH and recovery results remain UNRUN. Before execution, bind the
actual compiler/flags, GIO headers/pkg-config, matched native header/library
ABI/loader/provider, archive custody, rights, output/log namespace and separately
admitted resource/lifetime controls. Source acceptance supplies none of these.
