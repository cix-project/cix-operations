# NuGet mapping: observed input decisions

Card ID: nuget-mapping-observed-support-card.v1.
Private CIX43 support source, 12 October 2026 Australia/Melbourne.
Proposed `docs/support/nuget-mapping-observed-support-card.md`.
SOURCE_ONLY / NOT_APPLIED.

The selected mapping-method phase has **five observed returns and eleven
observed exact refusals**, all independently accepted as QUALIFIED PASS.
Use this card to resolve the mapping association. Its examples are logical
path arguments. Actual DLL/native/member bytes, package construction,
installation and runtime qualification remain separate inputs and outcomes.

## Decide which association needs correction

1. Retain the caller's exact selected source string, destination string and
   refusal or returned parent. Identify the actual owner-selected mapping
   record and original source/member supplier. Preserve the member's exact
   basename, case and byte identity.
2. Compare the actual source basename with the selected destination basename.
   A basename-mismatch refusal identifies a different name; it supplies no
   content-equivalence or permission to replace the requested member.
3. If the mapping record selected the wrong association, its actual owner
   chooses the correct source/destination record for the intended package,
   retaining the genuine member identity and selection receipt. If the
   requested member is missing, request that exact retained member and its
   provenance from its actual supplier through Iris/Eli.
4. If the destination is unsafe or uses backslashes, have the mapping owner
   select the intended package-relative destination, with forward-slash
   separators and without a leading slash, traversal or empty components.
   Preserve the original refusal as evidence of the supplied input.
5. Keep the original member when correction cannot be substantiated. Hand the
   unresolved association and supplier/owner action to Iris/Eli. Renaming an
   unrelated DLL or notice, case folding a member, weakening the checker or
   fabricating a native/provider/release selection cannot establish the
   requested association.
6. Keep a method return with its exact case/input scope. A changed mapping
   record is a new input; these historical observations do not certify a
   newly selected package or its producer/pack/install execution.

## Five observed logical mappings

Every source below is the original case argument, not a retained physical
file locator. “Returned parent” is the exact mapping result, including a
trailing slash for non-root parents.

| Original case | Source argument | Destination argument | Returned parent |
| --- | --- | --- | --- |
| `P_REF_DLL` | `/logical-inputs/Cix.Native.dll` | `ref/net8.0/Cix.Native.dll` | `ref/net8.0/` |
| `P_RUNTIME_DLL` | `/other-logical-inputs/Cix.Native.dll` | `runtimes/any/lib/net8.0/Cix.Native.dll` | `runtimes/any/lib/net8.0/` |
| `P_EXTENSIONLESS_LICENSE` | `/other-logical-inputs/LICENSE` | `legal/LICENSE` | `legal/` |
| `P_DOTTED_PARENT` | `/logical-inputs/NOTICE` | `legal/notices.v1/NOTICE` | `legal/notices.v1/` |
| `P_ROOT_README` | `/logical-inputs/README.md` | `README.md` | `""` |

`P_ROOT_README` returns the empty string `""` for the package root.
`P_DOTTED_PARENT` returns `legal/notices.v1/`: the dot in the directory
name does not change the returned directory interpretation.
The `net8.0`, `any` and `linux-x64` spellings in these case strings
provide no interpreter/framework/RID/platform/native compatibility outcome.
Iris/Eli still require the real selected package/member/target tuple for
those distinct stages.

## Refusal group 1: source basename differs from the selected member

These seven cases all raise ValueError with the exact string shown.

| Original case | Source argument | Destination argument | Exact ValueError message |
| --- | --- | --- | --- |
| `N_DLL_BIN` | `/logical-inputs/managed.bin` | `ref/net8.0/Cix.Native.dll` | `CIX360_F1_SOURCE_BASENAME_MISMATCH: expected Cix.Native.dll; received managed.bin` |
| `N_DLL_ALTERNATE` | `/logical-inputs/other.dll` | `ref/net8.0/Cix.Native.dll` | `CIX360_F1_SOURCE_BASENAME_MISMATCH: expected Cix.Native.dll; received other.dll` |
| `N_LICENSE_EXT` | `/logical-inputs/LICENSE.txt` | `legal/LICENSE` | `CIX360_F1_SOURCE_BASENAME_MISMATCH: expected LICENSE; received LICENSE.txt` |
| `N_README_NAME` | `/logical-inputs/readme.txt` | `README.md` | `CIX360_F1_SOURCE_BASENAME_MISMATCH: expected README.md; received readme.txt` |
| `N_NATIVE_NAME` | `/logical-inputs/native.bin` | `runtimes/linux-x64/native/libcix_native.so` | `CIX360_F1_SOURCE_BASENAME_MISMATCH: expected libcix_native.so; received native.bin` |
| `N_NOTICE_NAME` | `/logical-inputs/other-notice` | `legal/NOTICE` | `CIX360_F1_SOURCE_BASENAME_MISMATCH: expected NOTICE; received other-notice` |
| `N_DLL_CASE` | `/logical-inputs/cix.native.dll` | `ref/net8.0/Cix.Native.dll` | `CIX360_F1_SOURCE_BASENAME_MISMATCH: expected Cix.Native.dll; received cix.native.dll` |

Resolve the selected association through its owner. If the destination names
the intended member, obtain that actual retained member with its original
name/case/content/receipt, rather than relabelling `managed.bin`,
`other.dll`, `native.bin` or another text file as the requested member.
If the destination itself was wrongly selected, the owner may correct the
mapping record while preserving actual member identity and the intended
package selection. That decision and its new input need their own record;
this card does not choose it for the owner.
For `N_DLL_CASE`, preserve the observed case difference; a filesystem's case
behavior is not an observed mapping result or an authentic member receipt.

## Refusal group 2: unsafe relative destination

These three cases all raise ValueError `Unsafe relative path`.

| Original case | Source argument | Destination argument | Exact ValueError message |
| --- | --- | --- | --- |
| `N_ABSOLUTE_DEST` | `/logical-inputs/README.md` | `/README.md` | `Unsafe relative path` |
| `N_TRAVERSAL_DEST` | `/logical-inputs/LICENSE` | `legal/../LICENSE` | `Unsafe relative path` |
| `N_EMPTY_COMPONENT` | `/logical-inputs/LICENSE` | `legal//LICENSE` | `Unsafe relative path` |

Ask the mapping owner for the intended relative package path:
`N_ABSOLUTE_DEST` has a leading slash, `N_TRAVERSAL_DEST` contains
`..`, and `N_EMPTY_COMPONENT` contains a doubled separator.
For the original root README case, the recorded positive spelling is
`README.md`, not the negative `/README.md`.
For the recorded LICENSE positive, the selected destination is
`legal/LICENSE`; its source argument is exactly the distinct positive row
above. Preserve each full case identity when comparing these examples.
Do not silently normalize or rewrite a caller's mapping as if it had been
executed. Retain the input and obtain the owner's intended association.

## Refusal group 3: backslash destination

| Original case | Source argument | Destination argument | Exact ValueError message |
| --- | --- | --- | --- |
| `N_BACKSLASH_DEST` | `/logical-inputs/LICENSE` | `legal\LICENSE` | `Unsupported path characters` |

The observed `legal\LICENSE` destination raises ValueError
`Unsupported path characters`. The mapping owner selects the intended
forward-slash package path while retaining the original member association.
No Windows/native/loader result is supplied by this logical refusal.

## Minimal private handoff to Iris/Eli

Supply only the nonsecret facts needed for the actual association:

- Actual source/member identity: original supplier/custodian and source
  locator/revision or artifact identity, exact basename/case, byte count/hash
  and selected member role. A logical test path cannot fill these fields.
- The owner-selected mapping record, selection owner/receipt and exact source
  and destination strings, without substituting one member for another.
- Exact ValueError or returned parent, its original case ID when it is one of
  these sixteen, and whether it is retained historical test evidence or a
  newly observed caller result. Do not claim a new observation from a proposed
  correction.
- The precise unresolved decision: wrong mapping association, requested member
  unavailable, unsafe destination, unsupported separator, or a genuinely
  different condition outside these cases. Name the actual mapping owner and
  original member supplier action.
- For later package/native use, actual package/member/artifact identity,
  selected release/name/version/rights/text/NOTICE receipt, tool/target/RID/ABI,
  provider/loader and consumer tuple, custody and qualification evidence.
  Keep each supplied field scoped; leave the real missing field UNSUPPLIED
  with its existing Iris/Eli/custodian/rights owner.

Iris/original122 owns the selected mapping method and genuine outcome
corrections. Eli and the actual source/artifact supplier supply the required
original member; existing sole custodian owns later canonical materialization.
Sage owns this support note's conditional corrections. No customer case,
customer artifact or customer reply has been supplied or created by the card.

## What the accepted method stage supplies

Original122 ran one admitted phase using the unchanged accepted real SUT for
the fixed sixteen inputs. Its separately invoked ordinary method reader
verified all sixteen observations, and its ordinary custody reader checked
the retained copy. Both readers were original122 processes. Later
author-distinct reviewer41 and Quinn supplied independent outcome acceptance.

Five successful method returns and eleven expected ValueErrors demonstrate
the recorded mapping behavior. Full twenty cases—original sixteen package/
pack/ZIP cases plus four F1 producer/pack/ZIP/install cases—remain UNRUN at
this selected cut. No producer main, physical DLL fixture, NuGet pack/ZIP,
install, native/provider/rights/publication or full SDK/runtime outcome is
accepted by this method result or this source card. Later real supplied
tuples/results remain their own owner-selected stages, without a global
source-guidance gate.

## Private provenance appendix

Keep raw control/custody/tool identities here, outside the operator flow.
All observations below are retained historical evidence, not new execution
or a fresh physical scan by this card's author.

- Root selection: CIX43/edf3e897-667d-4996-82cf-1295b869d82e,
  complete4723B/SHA256
  `c2387c25096072a9f21ad83a3c3903d6f7cbdae6903e9b78b6d83dc233b99dea`.
- Original actual result CIX384/b1978e29 and final
  `493219de-55af-4945-9d0b-e6ee8ac1af23`; ten native carriers in that
  final's exact order concatenate with no added separators to
  695539UTF8B/SHA256
  `fda753f6cb414f442929976a3420a44bc6af5da6a462b7a0cc6d040878183108`.
  All26 complete embedded file-body byte/hash pins match. Raw embedded
  nanosecond JSON digits remain preserved; selected result DATA numbers were
  decoded losslessly as strings, with no executable SUT/helper evaluation.
- Fixed oracle `inputs/cases.json`:3207B/SHA256
  `56f9b4e0318aaeb1c74a020638b610f1975510b3d222d864905cfe508c68ffd8`.
  Actual `evidence/method-results.json`:101898B/SHA256
  `80b66f216692a1bc56d270baa032f20ca03f955956e20fd83db510664b30ee3c`.
  The complete ordered sixteen id/source/destination/kind/value rows exactly
  equal fixed positive.expected/negative.message DATA; no missing, extra or
  duplicate case.
- Original actual SUT `sut/prepare_release.py`:9656B/SHA256
  `c8901e334583553d70c2936a94c29b5c7f407909f2609eace3039528210131aa`.
  Necessary static source anchors: require12–14, relative25–32,
  mapping_target51–58. Destination validation precedes exact basename
  equality; the method returns empty for root or parent plus slash.
  The method examines the logical arguments; the selected observations
  supplied no actual member file bytes or producer-main invocation.
- Original observer `runner/observe.py`:6445B/SHA256
  `e0affcd3f4f20056e7f39f810bb8c6c539b5c38036667d6b11b9612dc9ed44d1`.
  Ordinary reader `runner/read_result.py`:6853B/SHA256
  `db503bce5701f74fdeb91b0bd2ad527a6160c2ea1cfaae1aaec89c8a9c5f131b`.
  Its actual `evidence/method-reader-receipt.json`:100069B/SHA256
  `de506089dd2e411e3f28fb212f82b4ccee6029e7329d878b7cd364101b93839e`,
  observationsVerified16.
- Complete independent reviewer41 report
  CIX384/e7657328-4621-45c4-a934-0f4871f7bf6f:
  23779B/SHA256
  `198e4ad56467049f2157256f9f9d7d3291b17246f4285f74d74ff6587e528c98`;
  separate ENTIRE readback/finiteSTOP
  `e1c9d83b-4e35-476b-8bea-c9bee256a32d`.
- Quinn final CIX384/073be240-2141-4da9-a8a9-271735e2fc34:
  5551B/SHA256
  `64fca2b2cf29fea06620259b1495edc564ab09fad75c16d9040a3864d2a90150`;
  ACCEPT QUALIFIED PASS at exactly sixteen-method scope.
  Iris owning CIX360/3fddb00f-a52b-4c4d-b840-474a74ccb420:
  3126B/SHA256
  `607a0976db4ea11fc1fe8043063d6c726506a035ed4fc5442678d75b4d17efc2`.
  Original360/7225ee68 source acceptance reused.
- Corrected Rowan close CIX140/1c0b7bbd-83b8-4efd-a5b7-d86903d1af39:
  full6575B/SHA256
  `873918685fc6907c7c9536c91cf02e67f8ca818d7254c296421d85e5b8c381e4`.
  Selected NuGet resource/custody/lifecycle CLOSED; final gross1236992B
  (ORIGINAL544768 plus FULLONE692224 including final launcher receipt).
  Full2097152B ONCEKEEP, no refund/new charge; finite occupancy released.
  This card attributes that close and does not reaccept the whole resource
  report or repeat unrelated phase evidence.
- Original physical phase was 12October2026 about05:37:30AEDT.
  Normal completion and ordinary readers occurred before fixed60/90 cutoffs;
  timer expiry/parent-death paths were unexercised. Controller plus one
  sequential child and source/tool/runtime BEFORE+AFTER were recorded.
  Sampled RSS/swap and native tool-visible process absence retain their
  recorded scope; universal peak/cgroup/no-swap/host/provider guarantees are
  unclaimed. These controls provide no new physical admission for this card.
- New card source author is existing Sage lead under
  CIX43/795b0175-6933-4966-bf60-5cb5b890a9d8, with actual useful pickup
  `91f96e5b-a8cd-44cd-baae-823253b0df97`. Full card freeze/native save,
  separate whole equality and finite sourceSTOP are its own later records.
  Quinn new-card source receiving follows an actual frozen note only.
  Proposed0644 is not a filesystem application. Existing solecustodian/Eli
  and Rowan current selected fit own any later physical integration.
  Existing specific private/publication/settings holds, retained failures/
  charges, original source/method/NOTICE/rights writers and Henri141
  lifecycle remain in their own lanes; no generic ACK or future job booked.
