# Squash plugin

This directory provides a native plugin for the quixdb Squash codec API. It
registers the codec name `cix`, reports a conservative compressed-size bound,
and implements Squash's splice interface. The splice callback drives the Rust
CIXG1/CIXG2 streaming encoder or decoder through a C ABI. It does not start a Python
process or buffer the complete source before encoding. Squash option `level`
maps to CIX levels 1–9; the default is 6.

## Build and install

Install Squash 0.8 development files and `pkg-config`, then run:

```sh
./squash/build-plugin.sh
```

The script builds the Rust release library and installs the shim, Rust shared
library and `squash.ini` under the plugin directory reported by `pkg-config`.
Set `SQUASH_PLUGIN_ROOT` to install into a user-writable plugin directory, and
`SQUASH_API_VERSION` if using a Squash API version other than 0.8. Use
`SQUASH_PLUGINS=/path/to/plugins` to select that plugin directory at runtime.

## Examples

```sh
squash -k -c cix -6 input.bin input.cix
squash -k -d -c cix input.cix restored.bin
cmp input.bin restored.bin
```

The archive is a versioned CIXG1/CIXG2 stream (`.cix`), not ZIP or gzip. The Squash integration
uses independent frames (64 KiB FAST/BEST, 32 KiB DEFAULT) and preserves normal Squash file/pipe
backpressure through its splice callbacks. Test dataset fixtures used to
validate the plugin are correctness inputs only. Compression data comparisons
remain restricted to Silesia.

## ABI and SDK qualification

Verify the exact host library against its release manifest before testing.
Use fresh processes for level-1 partial reads and writes, exact restoration,
read and write errors, truncation and invalid levels. Require the Squash 0.8
development SDK and record a successful build and load before claiming plugin
support. A library check alone cannot establish that the shim loads.

Record worker counts in every comparison. The ABI uses one worker and the
ordinary CLI defaults to up to four block workers. Both share the effort-dependent
default block size and selector. Keep measurements restricted to Silesia.
