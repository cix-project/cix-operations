# Internationalization

English source catalogs define human-readable messages. Stable IDs and typed arguments are machine data; rendered patterns are presentation. Translating a wrapper does not translate its legacy detail or establish complete application coverage.

**Verification status:** the corrected generator passed the selected private validation: seven tests, exact reproduction of the 43-definition/17450-byte baseline, and `--check` current/drift/invalid-schema exits 0/1/2 with no writes. Independent functional review and final resource/custody accounting accepted this result. Canonical installation and new-fragment composition remain pending; the three SDK Rust tests remain UNRUN.

## Editable sources

Edit `rust/cix-native/locales/en.json` or a separately owned `rust/cix-native/locales/en/<surface>.json` fragment. Each has schema `cix-messages-v1`, locale `en` and a `messages` object keyed by stable ID. This is an existing definition:

```json
{
  "schema": "cix-messages-v1",
  "locale": "en",
  "messages": {
    "cli.file.error": {
      "context": "Error for a named input. Preserve path bytes in I/O; isolate direction only in display. Legacy detail is tracked separately.",
      "parameters": {"path": "path", "detail": "text"},
      "forms": {"other": "cix: {path}: {detail}"}
    }
  }
}
```

Parameter kinds are `text`, `code`, `path`, `number` and `message`. Every form must use exactly its declared argument set; names may be repeated or reordered. Escape literal pattern braces as `{{` and `}}`; inserted values are not parsed again. For plurals, `plural` names a numeric parameter and English supplies `one` and `other`. Zero-argument diagnostics do not acquire count or status placeholders.

## Generation and ownership

From the canonical repository root, the directory containing `rust/cix-native`, the proposed repair accepts:

```sh
python3 tools/i18n/catalog.py
python3 tools/i18n/catalog.py --check
```

Generation validates all inputs before writing only `rust/cix-native/src/i18n_catalog.rs`. `--check` validates and compares bytes without writes. Inputs are the base English catalog followed by sorted English fragments. Output sorts IDs and parameters and preserves the existing Rust Definition/Parameter format with deterministic UTF-8/LF and delimiter/control escaping.

Validation rejects duplicate JSON keys or cross-fragment IDs, invalid source fields/schema/locale, unknown parameter kinds, malformed braces, omitted/extra placeholders and invalid numeric-plural/English-form combinations. Exit 0 means success; `--check` returns 1 for drift or a missing generated file. Schema or I/O failure returns 2.

Before adding fragments, a separately selected execution must reproduce the baseline's 43 definitions and exact 17450 bytes. The baseline and full SHA-256 are bound in [Sage's source contract](https://linear.app/maldous/issue/CIX-72#comment-af278113-2ed6-4845-9095-998674e132c6). Generation and test execution require their own finite selected scope.

English catalogs are authoritative. Never hand-edit the generated Rust file. Surface owners prepare separate fragments; the canonical repository custodian alone composes the shared output against current preimages. Native rendering uses embedded metadata and never invokes Python.

## Rendering and fallback

Construct a `Message` with its stable ID and exactly its declared typed arguments, then pass an explicit `Localizer`. Library rendering does not read or mutate ambient locale settings. Synthetic catalogs do not add a public C locale-selection API.

Unknown IDs return `UnknownMessage`; missing, extra or wrongly typed arguments return `InvalidArguments`. For valid messages, an absent/malformed translation pattern or a wrong placeholder set falls back to the complete English form, including English number formatting and direction. This fallback does not repair invalid typed arguments.

An RTL catalog isolates inserted text, code, paths and nested messages only in the rendered string. It does not alter the original values or filesystem/API operations. Preserve invariant options, routes, codes and statuses, and ordered opaque provider detail.

## Coverage and verification

Machine fields and ABI/wire behavior retain their contract. An explicitly selected OpenAPI description is human prose carried in JSON; rendering it does not change response semantics. Rclone JSON/status/error output remains outside its selected help fragment.

The Rclone help proposal uses a separate immutable zero-argument literal-string fragment. It does not establish Rust catalog interchange or locale discovery. Braces are literal there; argparse adapters preserve percent signs. Stock argparse headings/errors remain separately scoped.

Verify exact default-English output, typed-argument rejection and complete English translation fallback for each selected surface. Source inspection and synthetic fixtures do not establish complete language coverage, public C locale selection, production transfer qualification or acceptance of future revisions.
