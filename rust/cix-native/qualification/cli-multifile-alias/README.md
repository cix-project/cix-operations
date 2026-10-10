# Compiled uncix multi-file functional journey

This bounded Linux qualification exercises one previously unaccepted end-user
path: the same compiled implementation invoked as `uncix` restores separate
named files and continues after another input fails. It uses UTF-8 and
dash-prefixed names with `--`, preserves archive inputs with `-k`, verifies
forced corrupt-output atomicity, refusal to overwrite an existing output,
missing-input continuation, aggregate/per-file diagnostics and ambiguous
multi-file `-o` refusal before destination writes. No cixcat acceptance is inferred.

A fresh multi-file encode request creates the two archives used by the remaining
cases. No accepted archive, old 96-command campaign or legacy integration test
is replayed. Each fresh restore directory has independent preconditions. Named
restorations require exact bytes and empty binary stdout; failures require a
nonzero exit and useful stderr. The compiled CLI and its current source identity
are independently pinned before execution, rather than treating Cargo tests or
alias entry source presence as functional acceptance.

The external operator provisions a new admitted root with `clock.json`,
`pins/input-pins.json`, `private-bin/cix` (one exact selected binary copy), relative
`private-bin/uncix -> cix`, empty fixtures/phase-terminal/pins directories, and
private `home-tmp/home` and `home-tmp/tmp`. Run `python3 run.py /absolute/root`
inside its existing CPU0, hard512MiB, zero-swap cgroup. The root clock supplies
start/execution_end/whole_deadline, original_limit, binary_sha256 and exact
partition_MiB caps. At most16 CLI calls are admitted; this journey needs six.
The first fresh multi-file encoder requests256MiB memory; the five alias
restore/refusal cases retain64MiB. Every case uses one worker. Each stdout is capped128KiB/stderr64KiB.
All owned files, logs, failed attempts, empty directories and alias symlink belong
in the single full custody copy, with historical high-water accounting retained.

Each target PID/starttime is fsynced before the exec gate opens and reaped before
acceptance. Standard output, diagnostics and initialized-loader logs are separate.
Full input hashes are checked before and after calls; initializer providers and
available actual process mapping snapshots are reconciled. Sampling does not
prove exhaustive transient memory or complete mappings for very short processes.
CLI provider/library globals remain read-only. No compiler/Cargo run, native-core
edit, global install, benchmark, optimization, service activation or full CIX-11
completion is implied. An actual failure freezes evidence for a separately
bounded correction proposal; it does not authorize modifying the CLI here.
