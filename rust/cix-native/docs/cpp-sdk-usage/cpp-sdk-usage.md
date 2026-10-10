# Using the C++ SDK: streams and dictionaries

Private CIX-24 documentation candidate, 10 October 2026. These examples are source-derived from accepted installed consumers. At the original guide cutoff, these shortened samples were uncompiled and unexecuted. They subsequently passed the focused Linux compile/run qualification recorded below; the original consumers' qualification was not used as a substitute for this new execution.

Choose `cix::StreamEncoder` for independent-block CIXG1 encoding, `encode_callbacks` for a synchronous source/sink pump, or `cix::ZstdDictionary` for explicit dictionary-assisted frames. These interfaces do not provide a GUI or establish a speed or compression-ratio improvement.

## Installation and API availability

Use the SDK's installed public headers and matching native library, rather than mixing headers from a new candidate with an older library. Compile C++17 consumers. The existing SDK supplies CMake package metadata and pkg-config metadata; use the selected installation's documented configuration rather than a guessed linker path.

StreamEncoder is merged in [PR 15](https://github.com/cix-project/cix-operations/pull/15), commit `94d724d0af405de521b250606cf4f63ad83ebafd`. Dictionary ownership is merged in [PR 23](https://github.com/cix-project/cix-operations/pull/23), commit `1be75168ee60518b156d9d12af237738f2bf5bfa`, with independent installed-consumer qualification. The callback pump is present in the pinned public header and accepted installed consumer. This guide does not claim a new SDK install or release qualification.

## Encode a finite source through callbacks

The pump reads into caller-owned scratch, calls the native encoder and delivers pending output before another native call. A read callback returns a count no greater than its capacity; zero means permanent EOF. A write callback must return a positive count no greater than the offered length; short writes are drained. Both scratch buffers must be nonempty, writable, disjoint and valid for the entire call. Callbacks must not touch the encoder or reuse scratch concurrently.

The following small example uses the accepted consumer's FAST profile and one-worker configuration. The vector sink allocates in application code; the adapter does not hide output allocation.

```cpp
#include <cix_stream_callbacks.hpp>
#include <algorithm>
#include <cstring>
#include <vector>

std::vector<std::uint8_t> archive_bytes(const std::vector<std::uint8_t>& bytes) {
    auto options = cix::Context::default_options();
    options.profile = CIX_PROFILE_FAST;
    options.workers = 1;
    cix::StreamEncoder encoder(options);
    std::uint8_t input[13], output[3];
    std::size_t position = 0;
    std::vector<std::uint8_t> archive;
    auto read = [&](std::uint8_t* destination, std::size_t capacity) {
        auto n = std::min(capacity, bytes.size() - position);
        if (n) std::memcpy(destination, bytes.data() + position, n);
        position += n;
        return n; // zero only when this finite source is exhausted
    };
    auto write = [&](const std::uint8_t* data, std::size_t n) {
        archive.insert(archive.end(), data, data + n);
        return n;
    };
    cix::encode_callbacks(encoder, read, write, input, sizeof input,
                          output, sizeof output);
    return archive; // finish and all pending output have been drained
}
```

Successful return means the finish terminator and all pending output were drained. Callback exceptions propagate unchanged. Native failures retain `cix::StatusError`; invalid callback counts and scratch are rejected. On any failure, discard partial archive output and reset or discard the encoder before reuse. Destruction does not finish or emit output. The pump supplies no decoder, cancellation mechanism or full-engine routing.

## Drive StreamEncoder directly when block boundaries matter

`process(input, length, output, capacity)` reports consumed and produced counts for that call. Advance input by `consumed` and deliver only the first `produced` output bytes. Preserve input until consumed and output until delivered. `flush` ends a block; keep draining while the state requests output space. `finish` emits the archive terminator; repeat with output space until `CIX_STREAM_FINISHED`. Each adapter method performs exactly one native call, so a single call is not a complete drain loop. `reset()` retains ownership while resetting native state.

The encoder is move-only. Its destructor releases the native handle; copying is disabled. Calls on a moved-from encoder fail with invalid argument. Serialize calls and never move or destroy it concurrently. Input and output are caller-owned and disjoint; null pointers are valid only at zero length. This is independent-block streaming, without a full-engine routing or retained-history guarantee.

## Use and preserve a dictionary asset

The following source-derived example imports the accepted consumer's 1024-byte raw dictionary fixture and restores a 4096-byte input. The fixture demonstrates API use; it is not representative training data or a gain benchmark. Capacity queries and allocation are explicit application choices.

```cpp
#include <cix_dictionary.hpp>
#include <stdexcept>
#include <vector>

std::vector<std::uint8_t> dictionary_roundtrip() {
    using Bytes = std::vector<std::uint8_t>;
    constexpr std::uint64_t memory = 16 * 1024 * 1024;
    Bytes asset(1024), input(4096);
    for (std::size_t i = 0; i < asset.size(); ++i)
        asset[i] = static_cast<std::uint8_t>(i * 37);
    for (std::size_t i = 0; i < input.size(); ++i)
        input[i] = asset[i % asset.size()];
    cix::ZstdDictionary dictionary(asset.data(), asset.size(), memory);
    auto identity = dictionary.identity();
    auto options = cix::ZstdDictionary::options(3, 1024 * 1024, memory);
    auto size = dictionary.encode(options, input.data(), input.size(), nullptr, 0);
    if (size.status != CIX_STATUS_OUTPUT_TOO_SMALL)
        throw std::runtime_error("expected output capacity query");
    Bytes frame(size.written);
    auto encoded = dictionary.encode(options, input.data(), input.size(),
                                     frame.data(), frame.size());
    if (encoded.status != CIX_STATUS_OK || encoded.written != frame.size())
        throw std::runtime_error("dictionary encode failed");
    auto needed = dictionary.decode(options, identity, frame.data(), frame.size(),
                                     nullptr, 0);
    if (needed.status != CIX_STATUS_OUTPUT_TOO_SMALL)
        throw std::runtime_error("expected plaintext capacity query");
    Bytes restored(needed.written);
    auto decoded = dictionary.decode(options, identity, frame.data(), frame.size(),
                                      restored.data(), restored.size());
    if (decoded.status != CIX_STATUS_OK || decoded.written != restored.size()
        || restored != input)
        throw std::runtime_error("dictionary roundtrip failed");
    return restored;
}
```

`identity()` returns the identity needed by decode. Export dictionary bytes with `bytes(output, capacity)` and persist them together with identity for later restoration; a Zstd dictionary ID alone is insufficient. A fresh dictionary owner can import the exported asset. The accepted installed consumer also restored through a separate public C handle, independently of the C++ owner.

The dictionary is an immutable move-only native-handle owner. Moves are noexcept, move assignment releases the old handle, and self-move is supported. Nonempty buffers, options and identity objects must remain live and pairwise disjoint under the public C contract. Serialize calls; no concurrent move or destruction.

`DictionaryBufferResult` preserves status and written/required count. `OUTPUT_TOO_SMALL` leaves the caller output unchanged; inspect the required count and choose capacity within your limits. There is no hidden output allocation or retry. Other native errors throw `StatusError` carrying their exact status. A moved-from owner reports invalid argument. Wrong dictionary identity and invalid options are errors, not retryable capacity results.

`train` exists as a factory, but successful training evidence is retained from CIX-193/211. The CIX-274 installed consumer tested invalid training input, not a new successful training qualification. These examples perform no training.

## Context caller buffers: qualification is separate from merge

The pinned `cix.hpp` includes caller-buffer `Context::encode_into` and `Context::decode_into` alongside the allocating vector-returning `encode` and `decode`. These caller-buffer methods are the reviewed CIX-276 change. Quinn's installed qualification receipt `a9d65dac-3424-4113-8086-71ca9673d9da` supports its focused behavior; the inspected receipt set does not establish an exact merged identity. Header availability and qualification are distinct from a verified merge receipt. This guide gives no new caller-buffer Context sample.

The separately qualified design performs one native call, preserves OK/OUTPUT_TOO_SMALL and written/required counts without allocating or retrying, and retains native diagnostic errors. CIX-276's original source-custody deadline miss remains recorded; later integrity verification does not erase it.

## Handle failures and scope qualification

Catch `const cix::StatusError&` to inspect `status()`, and separately handle application callback/allocation exceptions. Preserve your original input or asset until success; do not deliver partial archives as complete products. Choose explicit native resource limits suitable for the selected operation.

This guide documents focused SDK contracts. Original installed-consumer passes are Linux and selected-library evidence. The two unchanged documentation samples subsequently passed the focused qualification below; their original uncompiled cutoff remains historical. Full release, other platforms, whole CIX-24/CIX-26, GUI, performance, and newly trained dictionaries are outside this guide's qualification.

## Later qualification — 10 October 2026 (Melbourne)

The two unchanged sample functions were compiled as separate translation units using g++ 13, linked with a minimal harness, and executed against the selected installed native SDK on Linux. All four recorded phases exited zero. The callback function encoded empty and 4096-byte binary inputs; a separate fresh public C stream decoder restored both exactly. The dictionary function restored its exact 4096-byte embedded raw-asset pattern without training.

Iris's execution receipt records START `327619.204713693`, execution STOP `327637.346902608`, and custody pause `327646.966280849`, within the original 100-second execution and 120-second whole limits. These are monotonic observations, not civil timestamps. The Melbourne date is 10 October 2026. Quinn independently passed the new execution, source/tool/header/provider bindings and custody; Rowan independently passed custody/accounting. The execution STOP SHA-256 is `23a98e7ba5aabe37f7a54623f40ca6dfd0e28d72118b23834678d94d736bfbff`; custody receipt SHA-256 is `272b77374d91800937985b9b61ebf9b2faefbe2bc3b42d94b49272a6b719eb5b`. Exact compiler, installed headers, library and initialized-provider hashes are bound in that execution receipt; actual selected native initialization was observed.

The executed callback source SHA-256 is `dc3bfcf98f22dd36d3847efb1d93b04376de23f557c6545776d506e017a3cc98`; dictionary source SHA-256 is `f5a327dbdbc05c17720dbc1f32c491e359bcf34b1bcbbe76d0015ee28bdbc7d2`. These hashes identify the standalone files and identical inline samples above. This later qualification applies to these two functions and the selected Linux SDK only. It establishes no new training, performance improvement, other-platform, full SDK or release acceptance. The original guide versions and qualification history remain preserved.
