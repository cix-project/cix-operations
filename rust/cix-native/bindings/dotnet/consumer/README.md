# Independent .NET complete-buffer consumer

CIX-256 adds a dependency-free net8.0 executable referencing the existing
`Cix.Native` project. It encodes deterministic 16 KiB binary and empty inputs
twice with explicit 1 MiB output capacity, checks repeated archive identity,
and checks using disposal, a second Dispose, and ObjectDisposedException with
valid arguments. A separate fresh public C ABI decoder process restores each
of the four archives and compares every byte with its input.

Run `python3 rust/cix-native/bindings/dotnet/consumer/check.py` from the pinned
issue checkout. The harness requires the exact retained offline receipts and
SDK 8.0.425/reference pack and runtime 8.0.31; missing or changed inputs fail
without downloads. It redirects both projects' intermediates and outputs to
unique issue-owned paths, clears NuGet sources, disables compiler sharing and
uses one inherited CPU. Actual maps, commands, results and resource samples
are saved in `evidence/cix-256/qualification/`.

This focused consumer check preserves the existing README's historical Linux
SDK 8.0.425 contract success. It does not qualify streaming, cancellation,
other platforms, a release matrix, or a native build from current main. The
native library is the separately accepted task-6 c950 component with matched
headers. Decoder logic is copied from the accepted Go consumer as a read-only
reference; existing consumers and wrapper sources are unchanged.
