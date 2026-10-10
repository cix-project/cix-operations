# Private CIX package installation and dependency guide
Evidence snapshot: 10 October 2026 (Australia/Melbourne). Documentation only; no commands below were executed for this guide.

Use the exact private artifact supplied with its accepted manifest, licenses and dependency receipt. The source reference used here is **cc130e0a5b78fa7bfa4a372a7193df48bce962ca** in [cix-project/cix-operations](https://github.com/cix-project/cix-operations/tree/cc130e0a5b78fa7bfa4a372a7193df48bce962ca), containing merged PR46–55. A source merge does not install or activate those products. Some repository README text describes “UNRUN at source freeze”; the later independent acceptance comments linked below establish the narrower executed private journeys.

## What is available

| Interface/package | Required host and dependencies | Installed layout and loader rule | Accepted evidence |
|---|---|---|---|
| Optional libarchive C ABI bridge, CMake package **1.0.0**, shared ABI **1** | Linux default NOCONFIG; C consumer, GCC13; implementation C++17/runtime; qualified CIX SDK and LibArchive development/runtime | Header in include; libcix_libarchive_c.so.1 and versioned target in selected libdir; lib/cmake/CIXLibArchive exports **CIXLibArchive::bridge**. Prefix-relative package metadata; Linux bridge RUNPATH **$ORIGIN**. CIX/LibArchive/C++ runtime remain external | [PR46](https://github.com/cix-project/cix-operations/pull/46), CIX300 Quinn **aa6a5e91-f312-4ef7-a834-f94265791832**: installed shared bridge, clean LANGUAGES C consumer, binary/empty tar, partial IO, callback42; 22 initialized providers |
| Node **cix-native-node 0.1.0** | Declared Node18+ / N-API8; actual accepted Node18; npm, qualified Node API headers/C compiler/CMake for addon preparation; exact native SDK and its system providers | Package-name require; node_modules/cix-native-node contains cix_node.node, adjacent libcix_native.so, package.json, index.d.ts, README. Basename NEEDED **libcix_native.so**, addon RUNPATH **$ORIGIN**; no LD_LIBRARY_PATH workaround in accepted run | [PR50](https://github.com/cix-project/cix-operations/pull/50), CIX262 Quinn **60320f7f-96b6-4b6f-a74d-83ad1968dab1**: real offline pack/install, package-name consumer, four fresh public C restores |
| Rust **cix-native 0.1.0** private Cargo package | Linux x86-64; source template rust-version **1.98**; exact retained Rust toolchain, package lock and offline registry archive/source/index closure; C toolchain/public C oracle for accepted cross-interface checks | Private unpacked crate selected by Cargo path, not a hand-injected old RLIB. Private CARGO_HOME/config/target/TMP; exact lock/checksum metadata. Builds library and public EncoderWriter/DecoderReader plus registered incremental_stdio example | [PR51](https://github.com/cix-project/cix-operations/pull/51), CIX302 Quinn **8ac6df70-1470-4d72-9a40-77d98eeab580**: 628 matching package members, 23 consumer checks, example, eight fresh public C restores |
| .NET **Cix.Native 0.1.0-cix-private** | Linux x86-64; .NET8, accepted SDK **8.0.425**, runtime/refpack **8.0.31**; exact separately supplied native SDK | Local nupkg feed → isolated NuGet package folder → independent app. Exact PackageReference; no ProjectReference. **Managed package contains no native SDK.** CixNative.ConfigureLibrary requires explicit absolute native path | [PR47](https://github.com/cix-project/cix-operations/pull/47) adds bounded System.IO.Stream adapters; [PR53](https://github.com/cix-project/cix-operations/pull/53), CIX36 Quinn **4c8389ca-8fc5-4a63-a8af-5d4321c26746**: actual package/assembly identity, 29 checks, eight fresh C restores |
| Java **cix-native.jar**, JNI shim | Linux; accepted coherent **JDK21** tools/JNI headers; C compiler/CMake for JNI preparation; exact native SDK | lib/java/cix-native.jar; lib/libcix_jni.so and adjacent lib/libcix_native.so. JNI basename dependency and **$ORIGIN**. NativeCix.load takes both explicit absolute library paths; later different paths rejected | [PR54](https://github.com/cix-project/cix-operations/pull/54), CIX36 Quinn **cf3a71f5-ca8b-4466-89c7-9a4316af30de**: installed-only javac/classpath/CodeSource, native maps, buffer/stream/lifetime, four fresh C restores |
| Go installed local module **example.invalid/cix/native** | Linux shared SDK; accepted **Go1.22.2**, cgo, qualified C compiler, pkg-config/pkgconf and full system/native closure. Module declares Go1.20; that declaration does not qualify every toolchain | share/cix/go/native/{cix.go,go.mod}; include/{cix.h,cix_stream.h}; lib/libcix_native.so; lib/pkgconfig/cix-native.pc. App uses installed local replace; pcfiledir-relative metadata embeds chosen-prefix RUNPATH. Rebuild app if prefix moves | [PR55](https://github.com/cix-project/cix-operations/pull/55), CIX36 Quinn **60be10e0-c583-4296-a958-ce78b9e38cbf**: actual cold installed-only module build/maps, buffer and bounded encoder, four fresh C restores |

These language receipts exercise the **independent-block CIXG1** APIs and stated public buffer contracts. They do not establish full-engine/retained-history/server behavior. Cooperative cancellation fences subsequent calls; it does not interrupt an executing native call. Output produced before an error must be discarded. Finish successful encoders explicitly; disposal is not a success/finalization receipt. Caller-owned streams/buffers retain their documented ownership.

## Choose and bind the package first

1. Obtain the private artifact and accepted manifest from its owner. The GitHub PR is source evidence, not a downloadable release binary. Keep source revision, full artifact digest, complete installed-member digests, exact tool versions, SDK header/native pairing and actual provider-map receipt together.
2. The Node/Java/Go/.NET and optional bridge journeys used the accepted **historical-component** SDK libcix_native.so, **5,480,376 bytes**, SHA256 **c950448f909f194e47d7afaa127541bf59acd3db443b1379a08d19f4792b9255**. “Current wrapper/adapter source” does not mean this native library was rebuilt from current main. The retained reference is /home/user/.local/share/cix/retained-output/sage-cix36-go-inputs-20261009/libcix_native.so with its matched public headers/input receipt; installed package copies have separate owned paths and identities.
3. Supply all exact transitive system dependencies recorded by that package's loader receipt, including the platform loader/libc, codec libraries and C++ runtime where present. Node/Java runtimes, .NET runtime, Go tools and libarchive are external prerequisites rather than universally bundled dependencies. Do not infer the complete closure from a successful find_package or a single native-library hash.
4. Preserve native/provider/tool and package licenses and notices. Node metadata declares MIT; that is not a blanket license statement for every bundled native/system component.

## Private setup/use examples

All /absolute paths below are placeholders for a supplied accepted prefix or a separately selected private preparation. Examples describe setup; they do not grant a new installation, build or test scope.

**C/C++ SDK and optional libarchive bridge.** The SDK source installer exports CIX::native and stages selected already-built artifacts; it does not build Rust. Its metadata identifies native-buffer-v1; cix_stream.h is a separate CIXG1 interface. Do not assume newer formats/dictionary headers are implemented by the historical c950 binary without matching acceptance. An existing installed bridge can be consumed by a C-only CMake application:

```cmake
cmake_minimum_required(VERSION 3.21)
project(private_cix_app LANGUAGES C)
find_package(CIXLibArchive 1 CONFIG REQUIRED)
add_executable(app main.c)
target_link_libraries(app PRIVATE CIXLibArchive::bridge)
```

Select bridge, CIX SDK and libarchive prefixes explicitly in CMAKE_PREFIX_PATH. Include cix_libarchive_c.h, initialize ABI/version/struct_size records, keep handles alive until archive_read_free/archive_write_free finishes, then destroy. $ORIGIN resolves adjacent libraries only; it does not discover dependencies in unrelated prefixes. The optional C ABI bridge is distinct from the external cix-tar-filter program adapter and is not stock registered libarchive CIX support. [Pinned bridge documentation](https://github.com/cix-project/cix-operations/blob/cc130e0a5b78fa7bfa4a372a7193df48bce962ca/rust/cix-native/adapters/libarchive/native-cixg1-c/README.md).

**Node.** Given the supplied local tarball, a fresh private application can install it with isolated cache and disabled scripts/network registry behavior:

```sh
npm install /absolute/artifacts/cix-native-node-0.1.0.tgz \
  --offline --ignore-scripts --no-audit --no-fund --package-lock=false \
  --cache /absolute/private/npm-cache
```

Application surface: `const cix = require('cix-native-node');`. Use Node Buffer inputs and safe-integer number options/capacities, not generic Uint8Array/bigint. Context provides buffer encode/decode; Encoder/Decoder provide process/flush/finish/reset/cancel/dispose. Each result returns data, consumed, produced and state; honor progress/backpressure. For separately selected package preparation, CIX_NODE_INSTALL_PACKAGE=ON plus absolute CIX_SDK_INCLUDE_DIR/CIX_SDK_LIBRARY/NODE_API_INCLUDE_DIR and private CMAKE_INSTALL_PREFIX builds/stages the addon; npm pack --offline --ignore-scripts uses private cache/destination. [Pinned Node instructions](https://github.com/cix-project/cix-operations/blob/cc130e0a5b78fa7bfa4a372a7193df48bce962ca/rust/cix-native/bindings/node/README.md).

**.NET.** Place the supplied nupkg in a private local feed. Use a NuGet.Config that clears other sources and names that feed, private NUGET_PACKAGES/DOTNET_CLI_HOME/TMP and separately owned obj/bin locations. The independent net8.0 project uses:

```xml
<ItemGroup>
  <PackageReference Include="Cix.Native" Version="[0.1.0-cix-private]" />
</ItemGroup>
```

Before creating handles, call `Cix.Native.CixNative.ConfigureLibrary("/absolute/qualified/libcix_native.so");`. Public CixStreams.Encode/Decode adapt System.IO.Stream with bounded scratch and caller streams left open. Keep the native library and its closure separate from the managed package; SDK presence does not supply that library. Verify package→installed→runtime DLL equality and actual assembly/native paths. [Pinned package instructions](https://github.com/cix-project/cix-operations/blob/cc130e0a5b78fa7bfa4a372a7193df48bce962ca/rust/cix-native/bindings/dotnet/package-consumer/README.md).

**Java.** A private JAR/JNI/SDK distribution is unpacked with path-safe archive handling into one explicit prefix. Compile application code against the installed JAR only, using the same selected JDK:

```sh
/absolute/jdk/bin/javac -cp /absolute/prefix/lib/java/cix-native.jar \
  -d /absolute/private/classes /absolute/app/Main.java
/absolute/jdk/bin/java \
  -cp /absolute/private/classes:/absolute/prefix/lib/java/cix-native.jar Main
```

Application calls NativeCix.load with /absolute/prefix/lib/libcix_native.so and /absolute/prefix/lib/libcix_jni.so. Use AutoCloseable Context/Encoder/Decoder and close them explicitly. Separately selected preparation enables CIX_JAVA_INSTALL_PACKAGE=ON with one coherent Java_JAVA_EXECUTABLE/Java_JAVAC_EXECUTABLE/Java_JAR_EXECUTABLE/JNI header selection and private prefix. [Pinned Java instructions](https://github.com/cix-project/cix-operations/blob/cc130e0a5b78fa7bfa4a372a7193df48bce962ca/rust/cix-native/bindings/java/README.md).

**Go.** The installed module is intentionally a local development identity; it is not fetched with go get. An independent application uses:

```go
module example.invalid/my-private-app
go 1.20
require example.invalid/cix/native v0.0.0
replace example.invalid/cix/native => /absolute/prefix/share/cix/go/native
```

Set PKG_CONFIG_LIBDIR=/absolute/prefix/lib/pkgconfig, unset PKG_CONFIG_PATH, and check cix-native metadata against the supplied installed headers/library. Use qualified local Go1.22.2, CGO_ENABLED=1/explicit CC, GOTOOLCHAIN=local/GOPROXY=off/GOSUMDB=off/GOENV=off/GOWORK=off, private GOCACHE/GOMODCACHE/GOTMPDIR/HOME/TMPDIR and single-job build. Accepted cold build used -buildvcs=false; avoid accidental VCS stamping of copied application directories. Keep -work artifacts. Do not use LD_LIBRARY_PATH to mask incorrect prefix linking. The earlier installed prefix used in acceptance was /home/user/src/cix-iris-go-installed-package-continuation-20261010/prefix; it is historical private evidence, not a general deploy destination. [Pinned Go instructions](https://github.com/cix-project/cix-operations/blob/cc130e0a5b78fa7bfa4a372a7193df48bce962ca/rust/cix-native/bindings/go/installed-package-consumer/README.md).

**Rust.** Unpack the exact private .crate into an owned prefix with safe member validation. Independent Cargo dependency:

```toml
[dependencies]
cix-native = { version = "=0.1.0", path = "/absolute/prefix/cix-native-0.1.0", default-features = false, features = ["default"] }
```

The explicit empty `default` feature matches the accepted CIX-302 continuation (`--features cix-native/default`); the source consumer template omits this explicit selection. This corrected example is not proof that the unmodified template or a fresh-root whole pipeline was rerun. Use the pinned consumer feature/lock configuration, qualified local toolchain and provided offline sparse metadata/archive/extracted-source checksums. Registry dependencies must remain an exact subset of the packaged lock; missing metadata is a prerequisite, not a reason to fetch. Own CARGO_HOME/target/TMP and keep server features disabled. Public EncoderWriter/DecoderReader/NativeOptions are the accepted application surface. The accepted Rust journey builds its own installed crate products; it is distinct from reusing c950 through FFI. [Pinned Cargo instructions](https://github.com/cix-project/cix-operations/blob/cc130e0a5b78fa7bfa4a372a7193df48bce962ca/rust/cix-native/bindings/rust/installed-consumer/README.md).

## Exact retained artifact bindings

| Artifact | SHA256 |
|---|---|
| Node private tarball, 1,549,900 bytes | 3603bc7f157de3166355ff452b27b051bdc6cb51ce8b40c7830fcdb4cca43489 |
| Node newly built addon | a24ca688b80c917f7fcabfc232db70701e1129104a42443aef5943fe4f8da9d7 |
| Rust private .crate, 628 regular members | 68e3af1b403145c03dad355e78aabf478aec6c1988425a8ee9913ae5741e0ef0 |
| .NET private nupkg | bbd0bf9faf7d08b79a9fe7614fd5199946d6d4a1fc4e2d457f91cedbfe41639f |
| .NET producer/package/installed/runtime DLL | e5e41fdcb7fbe638d5db367eb4dceb9a0c45af1015f187b5758b7fab7c05d728 |
| Java private distribution tar, four regular members | 608fbeac385b0c5b77c140d7372868a88fd25b45a4adfaf40795a984df1f9c63 |
| Java installed JAR | 1dae4ccbd492acdae49aad639430d425818dd6c4aa7d689b5d1a0d0b2400b711 |
| Java installed JNI shim | 5688e47f3ab46e85f2307c30ae303aadec31f241dbee07d77f8de95b040f2034 |
| Libarchive installed shared bridge | e22e5f4aaf11d09e54f10f387e093492d810b7896382abf8c35f30392bf1d4a5 |
| Go accepted independent app (tied to retained prefix) | ac79dbac0c180ba8f68781e8df1718637c61e31e976406402288ef10366eb7c5 |

Full installed members/provider/version/source chains are in the named Quinn comments and custody manifests, not replaced by this compact table. Source delivery manifests: Node58923b250e3b6fafb5d076d65956d1ad9ad3f5034d194a6ba71a04c231516dc0; Rust8f23184f54bf29a3402b55e3012ac9024ee5c3efdb4511b1cc330ad309f73291; .NET3baf73052e715272972256c6ad339d9ba28b5f6679ead1d4e255699c9e4299e2; Java7ebb871469b53bd58975977423480e147923653a8f7d5ace891dd31442aa6fdf; Go419377ffeeca4eba1b36d3fa7011d1764cfdd2bb7a114e0ac39f4f7b61991e4b. These bind source deliveries; they are not archive/runtime digests.

## Remaining prerequisites and qualification limits

- Distribution: a published release/feed, public module identity, consumer-ready dependency bundle/license inventory, repeatable target-specific package acquisition and public version policy remain missing. Existing private artifacts must be supplied by their owners; no registry publication is established.
- Relocation: Node/Java adjacency and $ORIGIN worked in their tested private installs, but arbitrary platform/prefix relocation is unqualified. Go binaries are explicitly tied to their build prefix. Libarchive CMake exports are designed prefix-relative; actual relocation, Release and multiconfiguration remain UNRUN. Preserve the exact tested loader closure.
- Hosts: Linux x86-64/private selected configurations are accepted. Windows/macOS, other architectures/toolchain revisions and broader declared Node/Go compatibility need their own actual package/load/consumer receipts.
- Reproducibility: Rust/.NET final continuations reused successful earlier stages; their corrected shipping fresh-root whole pipelines were source-reviewed, not rerun wholesale. Go reused its dated installed prefix read-only. Earlier failures stay failures; these receipts do not establish a clean fresh-machine installation for every command shown.
- Scope: full RC36, full-engine streaming, performance, release readiness and default-runtime activation remain open/separate. PR48/49/52 provide narrow CLI acquisition/report/output-dash improvements and do not install language packages. [PR48](https://github.com/cix-project/cix-operations/pull/48), [PR49](https://github.com/cix-project/cix-operations/pull/49), [PR52](https://github.com/cix-project/cix-operations/pull/52). Native routing was mocked in those focused CLI contracts.
- Adjacent integrations: the failed h5py/HDF5 consumer is not part of this accepted PR46–55 set and is not an installation prerequisite for the packages above. Its later diagnosis remains separately owned. Existing runtime activation hold is unchanged.

Prepared from connected GitHub metadata/pinned source reads and retained Linear acceptance comments only. No source edit, shell, browser, acquisition, provider rebuild/install, test replay, deployment or security change occurred.

