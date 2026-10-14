# Optional Python wheel and sdist source recipe

CIX-355 / Worker120 / accountable Iris. Frozen input revision
db90ee933c6cb818753b884caa9acd215351d634. This recipe is source-authored,
unmaterialized and unrun. It does not supply a native binary or public release.
Python is an optional consumer, never a standalone CIX prerequisite.

## Selected class and package members

The import package is cix_native. Only the two unchanged Python files in
members.json enter the wheel, together with generated METADATA, WHEEL, RECORD, cix-native-acquisition.json
and the actual selected license/notice files. No native library, provider,
header, executable, compiler, core source or source-tree cache enters it.
The sdist carries the six recipe files, release-selection.json, those two
source members, exact selected license texts and generated PKG-INFO, under one
normalized distribution-version directory. It rebuilds the same source class
without Git, a checkout or provider acquisition.

The wheel tag is py3-none-any and Requires-Python is >=3.10: no Python extension
ABI or platform binary is bundled. This tag describes the Python payload.
It is NOT compatibility proof for any external native artifact, interpreter,
CPU, minimum OS or transitive loader closure. Actual Python >=3.10 with ctypes
and its target native library need qualification. The native interfaces used
are CIX options/context/buffer C ABI v1, stream v1, dictionary v1 and formats
v1. NativeLibrary binds the entire maintained symbol set on construction.
A library containing only basic buffer exports is insufficient.

Native buffer decoding families/capabilities in cix.h do not imply full-engine
fallback. Streaming/file-like adapters support independent native CIXG1 blocks.
Standard-format methods are complete-buffer, at most 128 MiB input. Memory and
output limits are admission checks, not hard RSS enforcement. Cancellation
acts between wrapper calls and cannot preempt a native call or blocking I/O.
Do not advertise current source selection as full-product release acceptance.

## Selection and license boundary

Copy release-selection.template.json into a separately authorized selection
record; keep nulls until actual owners supply them. Before staging set status
to selected, supply distribution_name, canonical version, license_expression,
rights_receipt, independent_source_acceptance, materialization_authority and
toolchain_receipt. Select exact license_files rows with source (relative path
below the source root), unique filename, bytes and SHA256. The backend checks
these fields and member bytes; their presence is not proof that approvals are
valid. The receiving owner must verify every receipt's actual scope.

The maintained bindings/python/pyproject.toml working file now declares MIT.
The selected one-field Apache-2.0 to MIT correspondence was independently
source-accepted at CIX-355/b6a0cede-b710-416e-bfbb-662e38c7e3db and applied by
the canonical custodian at CIX-355/88421be6-05ca-4144-900e-588bd18a03d0 under
CIX-382. The complete current wrapper metadata is 363 UTF8 bytes with SHA256
0ebf7962afc774d06a48b28de0da1a097a4e47ec042035213b6a263b48d4a3e1.
Same-source CIX LICENSE preserves its CIX-authored user-space/library scope,
third-party terms, PAQ-inclusive full-engine GPL-3.0-or-later and the separate
experimental kernel adapter GPL-2.0-only. This metadata correction changes
no grant, NOTICE text, provider terms or package contents. Earlier retained
Apache metadata and unresolved-correspondence statements are dated preimages.

The release-selection record still requires its own selected expression,
approved exact text members, rights receipt, source/tool/artifact/member
correspondence and actual receiving authority. Current wrapper metadata alone
does not select those release fields or establish wheel, sdist, installed
native, full-engine or public-release acceptance. No historical provider
notice is silently attached to a Python-only wheel. Selected native delivery
retains its actual component/license/source obligations through 45/347 and
357 once; no second provenance inventory or final NOTICE composer is created.

The private distribution name may be selected without a registry upload.
The existing cix-native/0.1.0 values are historical source metadata, not an
authorized public identity. This backend accepts a canonical version subset
(release segments, a/b/rc, .post, .dev); epochs/local versions require a reviewed
recipe change. No editable install hook, extension build, bundled native route
or cross compilation is implemented.

## Native acquisition manifest

native_acquisition in the selection records the separate external artifact:
exact filename/hash, ABI and required exports, qualified acquisition receipt,
target triple/minimum OS, loader dependencies/provider closure and rights.
Those values are currently unresolved. No URL is guessed. The recipe never
searches PATH, downloads, compiles, imports cix_native or loads a native library.
The application passes an explicit absolute path to NativeLibrary. Obtain
only the separately selected native package/archive from its authorized
custodian, verify its actual checksum and target/loader/rights receipts, and
install/remove it using its OWN accepted lifecycle instructions. A runtime
load still uses the OS loader for transitive dependencies; explicit top-level
path does not eliminate that target-specific qualification requirement.
Bundled native wheels would need different member and platform-tag policy;
they are explicitly unsupported by this source implementation.

## Later admitted staging and builds (not executed here)

All placeholders below must be replaced by actual approved private paths and
identities; they are not existing artifacts. On actual Foo after Quinn source
acceptance and current sole-writer/resource/lifecycle admission, materialize
the six exact recipe literals and verify their published bytes/hashes/modes.
Use a fresh destination in an exclusively owned workspace. Select actual
Python/front-end versions and retain their hashes/receipts separately; backend
requirements are empty and it uses only stdlib. Frontend availability is not
assumed. Set PYTHONDONTWRITEBYTECODE=1 for controlled backend operations.

    python3 /OWNED/recipe/release_backend.py --source-root /SELECTED/source --destination /OWNED/fresh-stage --selection /OWNED/release-selection.json
    python3 -m build --no-isolation --sdist --wheel --outdir /OWNED/fresh-dist /OWNED/fresh-stage

A selected offline frontend must already be installed from exact retained
tool inputs. Disable network for the job; this recipe has no hydration route.
Each archive filename is returned by its hook; no wildcard is a custody pin.
Independently inspect the actual archive member set, bytes, modes, license
texts, metadata, wheel tags, RECORD hashes and output digest. The wheel has
regular 0644 members and stored ZIP entries with fixed timestamps; the sdist
uses regular 0644 PAX members, zero gzip/tar clocks and no symlinks. Timestamp
normalization for archive reproducibility never changes actual execution clocks.
Rebuild from the actual unpacked sdist in a separate admitted stage and compare
wheel bytes for the same exact selection/tool inputs. No reproducibility PASS
is claimed now. Existing outputs cause a failure rather than overwrite.
Failed partial stage/archive remains retained for owner reconciliation;
there is no automatic cleanup, retry, refund or resource release.

Changed-package checks for later qualification: missing/null selection,
changed module digest, extra selected module, duplicate/unsafe license name,
symlink/out-of-root source, invalid version and unsupported bundled mode must
reject without provider effects. Inspect that unlisted working-tree files are
excluded. Confirm prepared metadata exactly matches built wheel metadata.
These are newly changed recipe checks, not unchanged accepted binding tests.
No such check, AST parse, import, build or backend execution ran in this phase.

## Later installed consumer and remove instructions

Use a fresh selected virtual environment outside all source/stage directories.
Do not install into an externally managed system interpreter. Pin the exact
qualified wheel path/hash in a requirements file:

    SELECTED-DISTRIBUTION @ file:///ABSOLUTE/SELECTED-WHEEL.whl --hash=sha256:ACTUAL-WHEEL-SHA256

Then, in the separately admitted offline consumer scope:

    /OWNED/venv/bin/python -m pip install --no-index --no-deps --require-hashes -r /OWNED/wheel.requirements
    /OWNED/venv/bin/python -I /OWNED/recipe/qualify_installed.py --distribution SELECTED-DISTRIBUTION --version SELECTED-VERSION --native-library /QUALIFIED/ABSOLUTE/LIBRARY --native-sha256 ACTUAL-NATIVE-SHA256
    /OWNED/venv/bin/python -m pip uninstall --yes SELECTED-DISTRIBUTION

The focused consumer script checks actual installed metadata, venv import,
explicit-path/hash admission, binary and empty complete-buffer/file-like
restoration, malformed-data errors, closed-handle behavior and caller I/O
ownership. Run from a clean directory without PYTHONPATH/source injection.
This proposed focused check proves only its actual later observed scope.
It neither runs the old accepted 195/205/206 suites nor establishes all binding
APIs, provider capabilities or public-platform support.

After uninstall, run isolated find_spec for cix_native and installed metadata
lookup; both must show absence in the fresh venv. Inspect installed RECORD and
ensure all package files and dist-info/license entries are gone. Retain actual
before/after receipts and failed cases. pip removes Python files only; close
all contexts/streams/dictionaries and terminate consumers before separate
native-package removal. Shared native files must never be removed by this
Python uninstall. Remove the owned venv/stage/output only under its actual
custody and retention disposition.

OSError on load means investigate actual architecture/OS/transitive loader
dependencies or selected path; do not download a substitute or alter loader
permissions. Missing symbols means selected library does not meet the
maintained full binding API. NativeError carries a status; retain exact input,
limits and error without widening them as a workaround. A partial file-like
destination on errors/cancellation is caller-owned and needs its own cleanup.
Close owned native handles once via context managers; wrapper close is
idempotent. No runtime provider fallback is supplied.

## Remaining owners and next step

Iris receives the frozen source, coordinates Quinn's author-distinct acceptance
and joins installed-consumer evidence. Eli/custodian select native/export
members and ABI/target/loader closure. Sage/original notice owner resolve exact
license texts and tool inputs. Rowan admits actual gross original + ONE +
retained failures/resources/lifecycle before physical effects. Morgan and the
authorized identity owner decide public namespace/signing/registry action.
Current wrappers/core/header/SDK/CMake/consumer/NOTICE/exporter350/Cargo326/
Meson346/private348 and installer357 writers remain sole owners.
This source phase creates no grant, binary, tested package, integration, public
artifact, registry upload, issue Done or release acceptance.

Primary format references used for source design:
- https://peps.python.org/pep-0517/
- https://packaging.python.org/en/latest/specifications/pyproject-toml/
- https://packaging.python.org/en/latest/specifications/binary-distribution-format/
- https://packaging.python.org/en/latest/specifications/source-distribution-format/
- https://packaging.python.org/en/latest/specifications/core-metadata/

## Classified F1/F2 successor: exact paths, versions and finite cases

This additive section supersedes only the original F1/F2 path/version criteria.
All other original scope, source pins, selected-field nulls, owners and UNRUN
physical boundaries remain. The custodian b38bd31b-b206-46fc-9d87-95fb24367967
record supplied the dated 370-byte Apache-2.0 wrapper metadata and same-source
MIT first-party LICENSE. The later independent source selection and actual
canonical one-field application under CIX-382 resolved that wrapper metadata
correspondence; CIX-355/88421be6-05ca-4144-900e-588bd18a03d0 and the 363-byte
SHA256 0ebf7962afc774d06a48b28de0da1a097a4e47ec042035213b6a263b48d4a3e1
postimage retain the exact current boundary. This F1/F2 recipe correction itself
changes no terms, wrapper metadata or NOTICE text. The separate release-selection
expression, exact approved texts, member/artifact/rights receipts and native
delivery qualification are still required at their actual later stage.

F1 keeps the exact License-File value licenses/<basename> for every format.
The relative path is the same, but each root license directory differs:
- Original approved input: source_root/<selected source path>.
- Staged project and sdist project root: licenses/<basename>.
- Source PKG-INFO and wheel METADATA field: License-File: licenses/<basename>.
- Prepared .dist-info and wheel root license directory: .dist-info/licenses/.
- Prepared, wheel and installed full member:
  <normalized-name>-<version>.dist-info/licenses/licenses/<basename>.

The doubled licenses/ in that final path is intentional: the first segment
is the wheel/installation root license directory, the second preserves the
unchanged source-relative path. Exact approved text bytes are copied unchanged
at every stage. Merely comparing candidate metadata/RECORD is not the oracle.

F2 admits suffix numbers only as 0 or a nonzero leading decimal followed by
decimal digits. 1.0a0/a1, b0/b1, rc0/rc1, .post0/.post1 and .dev0/.dev1 remain
supported, as do ordinary canonical release segments such as 0.1.0. Corresponding
a00/a01, b00/b01, rc00/rc01, .post00/.post01 and .dev00/.dev01 refuse before
stage creation. No canonicalization is performed; epochs, local versions,
alternate spellings/separators/case and omitted suffix numerals remain outside
this deliberately selected canonical subset. Canonical selection is used
unchanged in source/sdist/wheel/prepared/installed identities.

The updated qualify_installed.py retains the original native consumer main
unchanged and adds two explicitly invoked finite correction modes. Both are
UNRUN here. The package mode loads the actual backend file only during later
admitted execution; it does not clone its regex/helper logic into a model.
It first requires a genuinely qualified selected configuration and original
module/license fixture bytes. Missing setup yields MISSING_SETUP, not a
successful refusal. An observed baseline path/member assertion failure yields
FAILED_BASELINE_CORRESPONDENCE. Positive mismatch is FAILED_POSITIVE_CORRESPONDENCE;
unavailable positive setup is MISSING_POSITIVE_BASELINE.

    python3 /OWNED/recipe/qualify_installed.py package --recipe /OWNED/recipe --source-root /SELECTED/source --selection /OWNED/selected.json --work-root /OWNED/fresh-f1-f2-cases

The actual selected baseline (retain its version and real receipts) must first
stage/build/check successfully. Under the exact same other configuration and
inputs, ten fixed canonical suffix0/1 positives then each stage/build with
prepared metadata, wheel, sdist and a real unpacked-sdist wheel rebuild.
Each paired negative changes VERSION ONLY, calls actual stage and must raise
exactly unsupported or unresolved canonical version with no destination
created. Other errors are MISSING_NEGATIVE_SETUP or FAILED_TARGET_REFUSAL;
accepted bad versions are FAILED_ACCEPTED_NONCANONICAL. Retain every output,
clock, digest and failure; this is no permission to expand an admitted budget.

Independent fixed expectations use selected original license/module bytes
and the precise complete member paths stated above, not candidate metadata,
RECORD or candidate _dist_info. The authored checks compare original-to-stage,
original-to-prepared, original-to-wheel, original-to-sdist and byte-identical
wheel rebuilding from the actual unpacked sdist. All License-File fields are
checked against the same fixed licenses/<basename> values and versions against
the fixed admitted case identity. Existing RECORD inspection remains separately
required; it is not the sole source of expected paths or expected bytes.
The package mode emits installed/native UNRUN and proves no target installation.

After independently qualified exact wheel installation into the selected fresh
venv, run the second mode from outside source trees (also later admission only):

    /OWNED/venv/bin/python -I /OWNED/recipe/qualify_installed.py licenses-installed --selection /OWNED/selected.json --source-root /SELECTED/source

For each installed case, supply that case's actual selected.json/version; do
not point a suffix case at the original baseline version. This mode inspects
actual installed inventory/full fixed .dist-info/licenses/licenses/<basename>
paths, same License-File fields and exact original selected UTF8 text bytes.
It requires selected installed identity and paths within the chosen venv.
Missing distribution/fixture is MISSING_INSTALLED_SETUP, not successful refusal.
Retain selected installed member removal observations using the existing
uninstall procedure. Original consumer main remains a separately invoked,
already authored native-use recipe; it is not silently run by either mode.

Ordinary canonical baseline0.1.0 is an explicit positive qualification
requirement if the actual selected baseline uses a different version: repeat
the admitted package mode with the identical configuration except version0.1.0,
its fresh output root and actual later installed selection, or record it UNRUN.
This is an independent positive expectation, not an inferred PASS from the
numeric source pattern. No unchanged 195/205/206 suite is replayed.

Primary correction rules:
- https://packaging.python.org/en/latest/specifications/binary-distribution-format/#the-dist-info-licenses-directory
- https://peps.python.org/pep-0639/#add-license-file-field
- https://packaging.python.org/en/latest/specifications/version-specifiers/#integer-normalization
- https://packaging.python.org/en/latest/specifications/source-distribution-format/#source-distribution-file-name
