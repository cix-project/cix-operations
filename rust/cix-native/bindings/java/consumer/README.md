# Independent Java complete-buffer consumer — CIX-255 / RC36

Run from this accepted native issue checkout with the already staged receipt and exact tools:

```sh
/usr/bin/python3 rust/cix-native/bindings/java/consumer/check.py
```

The harness verifies the Sage Java input receipt and all its file bindings, builds only the existing JNI CMake shim, and compiles the unchanged NativeCix wrapper plus this external consumer with plain javac. It uses OpenJDK 21.0.12.1, GCC 13 and CMake 3.28 at explicit paths. The c950 accepted task-6 component library and matched headers retain their historical product provenance; this is not a build of the current main native library.

Consumer produces bounded deterministic 16 KiB binary and empty archives twice through one Context, with one worker and FAST profile. Four separate issue-owned public C ABI decoder processes check exact lengths and byte equality, including NULL/zero restoration. The C oracle adapts the accepted Go/Node oracle logic as a read-only reference. Java also checks same-pair loader idempotence, actual native/JNI process mappings, AutoCloseable, double close, and IllegalStateException on encode and decode after close.

Outputs, classes, JNI build, fixtures, loader maps, logs and resource samples live in evidence/cix-255. HOME, TMPDIR, XDG_CACHE_HOME and java.io.tmpdir use its cache. Payload processes inherit CPU0. Java and javac use finite 64 MiB heaps, 96 MiB metaspace and 32 MiB code caches; runtime stack size is 512 KiB. Native options use 64 MiB memory and 1 MiB output bounds. These options are not process containment.

The harness samples the entire existing primary cgroup conservatively against the 2,000,000,000 B ticket ceiling and requires zero swap. The shared primary/ancestor cgroup limits remain unchanged. Sampling is not a per-ticket hard memory cap; it includes other workers and can stop on their usage. The cumulative payload budget is 600 seconds and owned gross storage limit is 268,435,456 B; existing shared staging is recorded once and is not copied. This bounded check covers no stream, cancellation, alternate-library or other-language replay.

Eli freezes the source candidate and evidence; Quinn performs one independent exact-candidate review. Morgan owns durable custody, ordinary private PR and serialized integration. A focused PASS is not review acceptance or Done. Re-running the harness mutates evidence; use a fresh authorized evidence root after the handoff freeze.
