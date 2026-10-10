# Installed Rust Cargo consumer

This independent application depends on an unpacked private cix-native 0.1.0
package through Cargo and uses only public EncoderWriter, DecoderReader and
NativeOptions APIs. It does not link a previously built RLIB by hand. The
qualification also builds and runs the installed package's incremental_stdio
Cargo example; prior direct-rustc qualification is retained separately.

The application authors bounded binary, empty and multiple-block archives with
fragmented reads and partial writes, verifies fresh public Rust restoration,
and checks caps, malformed/truncated/trailing input, source/sink/flush errors,
cooperative cancellation and lifetime after errors. Every successful retained
archive also receives a fresh public C ABI restoration. Fixture collectors use
bounded memory only in this test application; application buffering uses fixed
borrowed scratch and the existing adapters.

Native limits are codec admission controls, not process RSS limits. Cancellation
uses the existing AtomicBool contract at native operation boundaries and does
not promise interruption of an in-flight call. Partial output can precede a
failure and must be discarded. Encoding explicitly finishes only on success;
Drop never finalizes. Borrowed caller objects remain available after the adapter
is dropped. The installed journey targets Linux x86-64 and independent-block
CIXG1, not full-engine, retained-history or cross-platform release acceptance.

qualify.py requires a separately granted native START.json, a frozen source
manifest and verified tool/provider inputs. It creates an offline private
package, extracts it into its private prefix, and builds the current library,
existing example and external application with Cargo. It uses an owned
CARGO_HOME/config/lock/target/TMP and read-only retained registry source. Missing
offline metadata or dependencies stop without a network/cache fallback. No
registry publication, global install, shared Cargo writes, native provider
installation or runtime activation is part of this check.

All builds and functional fixtures are unrun in the source phase. A separate
source-bound qualification must establish usable package and installed-consumer
results before that outcome is claimed.

Qualification uses a private offline Cargo home with only pinned sparse-index metadata copied into the target partition. Retained registry archive and extracted source caches remain read-only inputs; every archive checksum and extraction marker is checked. Physical storage counts each device/inode once, while preserving alias paths. The selected native allowance is 648 MiB, including target 320 MiB and ONE custody 256 MiB; the original 2700-second clock remains fixed. The external consumer explicitly enables the crate's empty default feature to match the installed library; server features remain disabled. Consumer registry versions/checksums must be an exact subset of the packaged lock.
