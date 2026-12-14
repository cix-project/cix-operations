# CIX operations

Private coordination and operations material. Linear is the authoritative record
for work assignment, decisions, handovers, reports and delivery history. Source
contracts and executed technical evidence remain in the product repository and
are linked from Linear. This directory is the recovery copy and configuration
source, not a competing backlog.

Team: https://linear.app/maldous/team/CIX/all

Projects:
- https://linear.app/maldous/project/cix-next-release-952f86349253
- https://linear.app/maldous/project/cix-managed-service-rollout-1cad16b1273d

No automation is active merely because its prompt/configuration exists here.
Public repository activation, product publication and RC51 benchmarks remain on
hold. Never commit credentials, raw customer secrets or private evidence to a
public repository. The private recovery destination is
https://github.com/cix-project/cix-operations (Actions disabled).

See `docs/working-agreement.md`, `docs/service-runbook.md` and
`docs/linear-feature-register.md`. Import records retain stable source IDs;
existing requirements must be updated by ID, never recreated on a retry.

## Main-only product and R&D source consolidation

The product source described below is consolidated into this private operations repository at the same relative paths. Historical statements above about a separate product source describe the previous layout. Corpora and generated outputs remain external; source selection and external dependency requirements are recorded in the reviewed migration manifest. No automation becomes active from configuration alone.

### Preserved product README at 2212daa2

# Colour/Index Compression Research

## Local research checkpoint

Research computation runs locally; do not trigger GitHub Actions. The verified
2026-09-28 checkpoint and remaining corpus gates are in
[the local research report](docs/research/2026-09-28-local.md).

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[dev,fast-bwt,benchmarks]'
OMP_NUM_THREADS=1 .venv/bin/python -m pytest -q --timeout=45
```

New streams use `CIXM6` for the count-vector portfolio. The current decoder also
reads `CIXM5`; older decoders need upgrading to read `CIXM6`.

CIX is an experimental **universal, lossless, streaming compressor**. The canonical
direction is direct 256-symbol multinomial/type-class coding combined with generic
byte-statistical models.

For a block with byte counts `n_0 ... n_255`, its exact order is represented inside the
multinomial type class:

`n! / (n_0! n_1! ... n_255!)`

Context-conditioned variants partition a stream into deterministic context buckets and
multinomial-code each bucket directly.

## Universal-codec rule

CIX must behave like gzip, bzip2 or xz: the same codec must work on arbitrary bytes.

The canonical encoder must **not** select models from:

- file names, extensions or MIME types
- magic bytes interpreted as a known format
- natural-language or source-code recognition
- image dimensions or media semantics
- executable instruction-set knowledge
- corpus member names
- constants chosen for one benchmark file

Model selection may use only generic properties measurable from the byte stream itself:
frequency distributions, runs, repetition, contexts, distances, deltas, autocorrelation,
candidate transform cost, and bounded resource budgets.

A reversible algebraic transform may compete only when its parameters are generic and its
complete physical representation wins by Minimum Description Length.

## Current architecture

- direct 256-symbol multinomial/type-class coding
- context-conditioned multinomial coding
- binary colour/index coding as the two-symbol special case
- arithmetic/range realization for large type classes
- LZ match/literal/length/distance substreams
- BWT + MTF + run substreams
- adaptive and persistent byte-context models
- generic byte/word XOR, delta, delta-of-delta and shuffle transforms
- bit-plane combinatorial coding
- sparse dominant-symbol and run models
- exact-block deduplication
- adaptive and content-defined streaming chunk boundaries
- raw fallback for incompressible regions
- optional bounded transform-chain search

Every block competes under complete physical size accounting. No claimed gain counts
unless the result is lossless, self-describing, round-trip verified, and includes all
selectors, model metadata, framing and checksums.

## Streaming

The CIX stream is open-ended:

- blocks can be emitted before final input size is known
- block boundaries can move as statistics change
- models can change from block to block
- decoder output can be produced as frames arrive
- history can persist across frames
- the footer verifies final byte count and checksum

## CLI

- `cix file` — automatic compression
- `uncix file.cix` — exact restoration
- `-1` through `-9` — increasing generic search effort
- `--extreme` — broad bounded search
- expert controls for chunking, history and generic model families

## Benchmark evidence stack

CIX uses a fixed evidence order. A result does not graduate to a stronger claim until it
survives the earlier tiers under the same format-agnostic codec policy.

1. Canterbury + Calgary + Artificial — fast architectural gate and pathological checks.
2. Silesia — primary heterogeneous general-purpose leaderboard gate.
3. Canterbury Large — large-file scaling, reported per member rather than as one average.
4. enwik8 — 100 MB long-context/text modelling gate.
5. enwik9 — 1 GB maximum-compression/text-modelling gate.
6. Pizza & Chili Repetitive Corpus — long-range repetition and deduplication stress.
7. Frozen modern CIX real-world corpus — immutable, hashed contemporary formats and mixed
   assets, used only after the public standard corpora.

Canterbury alone is not an optimization target. Improvements that merely trade one
corpus-specific trick for another do not count as architectural progress. Silesia is the
first benchmark used for an external leaderboard-style claim because its published
score is the total number of bytes from compressing its 12 files individually.
