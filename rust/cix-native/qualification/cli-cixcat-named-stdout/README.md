# cixcat named-file stdout qualification

This consumer executes thirteen alias-specific journeys against a SHA-bound existing CLI renamed `cixcat`. It restores retained G1/W1 binary fixtures to file-backed stdout, checks Unicode/dash-prefixed names, omitted stdin, explicit output `-`, empty output, input/parse/integrity errors and a real closed-reader Unix pipe. It performs no encoding or build.

Run `python3.12 -B run.py /private/binary/cixcat /private/fixtures /private/root` after supplying the admission clock in `START.json` and provider pins in `binary/input-pins.json`. Fixture filenames and full SHA-256 identities are declared in the consumer. An outer qualification helper prepares these inputs and verifies the complete retained input closure before execution.

Each command uses 64MiB accounted decode memory and one worker, with a 20-second deadline. The admitted process scope enforces CPU0 affinity, a 256MiB hard memory limit, zero swap, and a strict descendant cgroup guard. Thirteen commands are required; at most sixteen may be admitted by this helper. Stdout is limited to 8192 bytes and stderr to 65536 bytes per command. Loader traces are separate and bounded by the evidence partition.

Success requires byte-exact positive stdout and clean stderr. Input/option failures require nonzero status, stderr diagnostics and empty stdout. Truncation/integrity failures may emit a bounded correct-data prefix; that is recorded as a failure, never successful restoration or atomic stdout. A closed pipe must produce a nonzero status, with its signal or diagnostic retained.

The frozen result preserves every command, error, timestamp, actual initialized loader provider and cleanup outcome. These cases do not establish broader streaming/backpressure, internationalization, platform or full CIX-11 acceptance.
