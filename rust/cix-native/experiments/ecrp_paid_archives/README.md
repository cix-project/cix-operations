# Focused paid-archive qualification

`core_paid_archives.rs` is the unchanged, independently reviewed manual integration harness from CIX265/267. It is retained outside Cargo's automatic test discovery because it writes evidence and requires an explicitly bound fixture, output root, native providers, resource limits and separate decoder processes.

In an isolated qualification checkout, place it in `tests/core_paid_archives.rs`. Bind `CORE_QUALIFICATION_ROOT`, `CORE_ORIGINAL_PATH`, `CIX_DATA_ROOT` and the ordinary private native linker directory. Use the existing owner-scoped execution limits; this file does not grant execution authority.

Run `encode_six_paid_archives_and_actual_selector` once, then run `independently_restore_one_paid_archive` in a fresh process for each of the six mode archives and `selected.cix`, setting `CORE_ARCHIVE_PATH` each time. Require exact restored bytes and SHA256, complete archive cost agreement with actual selector trials, and a selected minimum among completed eligible candidates. Tie policy and omission reporting are covered by the focused selector tests.

Accepted synthetic-fixture result: modes 0–5 produced 381, 382, 384, 381, 384 and 384 bytes; existing GOT won at 372 bytes. This establishes a 3-byte specialist improvement over mode 5, with no overall winner gain, real-corpus ratio or performance claim. Timing and failure evidence remain external in the frozen qualification receipt.
