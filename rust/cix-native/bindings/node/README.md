# CIX Node-API binding

This dependency-free C Node-API addon is an **installed CIX SDK consumer**. It requires N-API 8 because it uses object type tags to reject borrowed or forged receivers before native handles are interpreted. Configure CMake with absolute `CIX_SDK_INCLUDE_DIR`, `CIX_SDK_LIBRARY`, and `NODE_API_INCLUDE_DIR`; it never downloads packages, runs CIX, searches `PATH`, or builds the SDK.

`new Context(options)` exposes complete-buffer `encode(Buffer)` and `decode(Buffer)`. `new Encoder(options)` and `new Decoder(options)` expose the independent CIXG1 stream ABI: `process(buffer, capacity)`, `flush(capacity)`, `finish(capacity)`, `reset()`, `cancel()`, and `dispose()`. Each stream result is `{ data, consumed, produced, state }`. `dispose()` is idempotent and finalizers dispose abandoned native handles. Calls copy output into a Node Buffer; capacity, produced-total, input+output temporary buffers, and configured output/memory limits are checked before native entry.

`cancel()` is truthful cooperative cancellation: it blocks later addon calls, but the installed v1 C ABI has no native cancellation handle and cannot stop a call already executing. `reset()` clears this local cancellation fence. This addon does not claim full-engine routing, retained-history streaming, or a process-RSS hard limit.

`test/contract.js` is dependency-free and requires `CIX_NODE_ADDON` to name the explicitly built `.node` file; it never attempts a build.

## TypeScript package surface

`package.json` and `index.d.ts` describe the compiled `cix_node.node` add-on. The binding accepts **Node `Buffer`** inputs and JavaScript safe-integer `number` options/capacities; it does not accept generic `Uint8Array` inputs or `bigint` values. The package requires Node 18+ with N-API 8 and a compiled installed-SDK native add-on. It remains an SDK buffer/stream consumer and does not expose CIX full-engine capabilities.


## Private Linux package install journey

Configure with the explicit installed SDK/header inputs above and
`-DCIX_NODE_INSTALL_PACKAGE=ON -DCMAKE_INSTALL_PREFIX=/absolute/private/package`.
Build only `cix_node`, then use `cmake --install` to stage the addon, the supplied
`libcix_native.so`, package metadata, declarations and this README. Linux addon
install RUNPATH is `$ORIGIN`, so it binds the adjacent SDK library. This opt-in
staging mode leaves the supplied SDK and addon C implementation unchanged.

From that private package directory, run `npm pack --offline --ignore-scripts`
with an explicitly private cache and pack destination. In a fresh application,
install the resulting local tarball with `npm install --offline --ignore-scripts
--no-audit --no-fund --package-lock=false`, using an explicitly private cache.
Application code then uses `require('cix-native-node')`; it does not load an
absolute addon path. No registry download or global install is needed.

The included native SDK is an explicitly supplied accepted binary, not a new
full-engine build. Node and the native library's system provider dependencies
remain external and must be identified and available. This package does not
bundle every transitive system library, promise arbitrary-platform relocation,
or activate a default runtime. Preserve the supplied binary's source/license
provenance and actual provider identities with the private artifact receipt.

`installed-package-stream-consumer/main.cjs` is an independent application
fixture, copied into the fresh application after local installation. It consumes
bounded binary/empty inputs, checks incremental progress/backpressure and
flush/finish, cancel-next-call/reset/isolation/disposal, and truncated decode
failure. A separate accepted public C decoder must restore every newly produced
archive; a producer marker alone is not an end-to-end qualification.

These pack/install/runtime checks are authored here and remain UNRUN until a
separate bounded qualification records actual inputs, package contents, calls,
provider identities, resource controls and custody. Historical accepted opaque
addons and failed resource-lease runs remain separate evidence. Qualification
of this path must build the addon from its pinned current C source.
