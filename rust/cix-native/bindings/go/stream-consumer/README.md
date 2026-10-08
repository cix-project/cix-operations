# CIX-259 independent incremental stream consumer

This external Go module imports the existing local binding and emits bounded
CIXG1 independent-block streams. The focused Linux consumer run passed: four
Go-produced archives were restored byte-for-byte by separate C processes using
only the public installed stream decoder ABI. The fixtures were fragmented binary
(65,539 bytes), empty input, an unrelated handle (4,111 bytes), and a completed
stream after Reset (8,184 bytes). Calls record actual Consumed/Produced/named State,
preserve unconsumed suffixes, drain backpressure, and bound iterations/output.

The run also verified that local Cancel rejects the next Process, Flush and Finish
calls with ErrCancelled and zero progress, while an unrelated handle remains
usable. Reset permits a fresh completed stream. Cancellation is a cooperative
local gate and does not interrupt an in-flight native call. This outcome does not
qualify the whole Go suite, full-engine streaming, other platforms or the broader
CIX-36 matrix; accepted complete-buffer consumers were not replayed.

## Inputs and invocation

Use the verified installed CIX-251 prefix, whose cix.h, cix_stream.h and native
library pins are retained in input receipt SHA256
311ce5715045e8411b0a32458b6b22fe8e08a66cacb7b3a3751b5b25f6c2d3f1.
The native library is pinned to
c950448f909f194e47d7afaa127541bf59acd3db443b1379a08d19f4792b9255.
Existing host dependency metadata, headers and libraries are bound by receipt
SHA256 d473ba734f8ae52f38289453d1bfd1b1b42122ecdefd4a8a1813c98112c48523.

The caller sets CIX_STREAM_PREFIX to that installed prefix and CIX_STREAM_WORK to
an absolute issue-owned work directory, then invokes `bash run.sh` from this
directory beneath separately admitted resource monitoring. The script sets
PKG_CONFIG_LIBDIR to the SDK's lib/pkgconfig directory first, followed by
/usr/lib/x86_64-linux-gnu/pkgconfig, and clears PKG_CONFIG_PATH. This retains the
selected SDK metadata while resolving its existing zlib, zstd and Brotli host
metadata dependencies. Explicit SDK include/library paths and loader readback
bind the actual library; metadata search alone does not prove runtime closure.

The script uses the local Go toolchain, disables module proxy and checksum-service
access, and keeps Go build/module/temp caches under CIX_STREAM_WORK. It captures
compiler subtools, include/link discovery, ldd and LD_DEBUG loader evidence, Go
progress, four C decoder results, byte comparisons and hashes. No SDK rebuild or
network acquisition is required by this recipe.

`run.sh` is not a scheduler or resource monitor. In the accepted focused run,
`python3 evidence/monitor_successor.py` externally launched `bash -x run.sh` after
one-CPU affinity and thread limits were applied. The monitor checked required
primary/parent cgroup placement and zero swap, sampled summed producer/descendant
RSS against a decimal 2,000,000,000-byte ceiling and accounted issue storage under
a 536,870,912-byte allowance. Sampling every 0.2 seconds does not establish an RSS
hard cap, unsampled peaks or complete discovery of every short-lived descendant.

## Recorded outcome and retained failures

The first attempt stopped at pkgconf dependency resolution because its SDK-only
metadata search excluded the existing host dependency metadata. The second
attempt compiled the C decoder but stopped during the Go build on a monitor
FileNotFoundError; neither attempt ran consumers. Both frozen failures remain
valid historical records. The lost path was not retained, so the original error
cannot conclusively be attributed to a disappearing process. The later authorized
monitor correction separated required controls/root checks from confirmed
identity disappearance and made owned cleanup independent and bounded.

The subsequent focused run exited zero, with four exact C restorations and the
local Cancel/Reset assertions above. Its evidence is recorded in
`evidence/monitor-successor/acceptance.json`, `STOP.json` and `resources.json` in
the retained CIX-259 output. Cumulative payload time was 9.112268 seconds against
the 600-second allowance, including the retained prior attempts. Observed
process identities were reconciled with no matching residuals; live TERM/KILL
escalation was not exercised. Actual compiler/link/load closure is retained in
that output. This README correction reuses those accepted checks and adds no
consumer or build replay.

Morgan owns durable custody, publication and serialized integration. Quinn's
same affected review binds the exact candidate and documentation; a passing
focused result alone does not establish publication or parent completion.
