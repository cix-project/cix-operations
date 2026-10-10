#ifndef CIX_H
#define CIX_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define CIX_ABI_VERSION_1 UINT32_C(1)

/** Opaque context allocated by #cix_context_create. */
typedef struct cix_context cix_context;

/** Status returned by the versioned native C ABI. */
typedef enum cix_status {
    /** Operation completed. */
    CIX_STATUS_OK = 0,
    CIX_STATUS_INVALID_ARGUMENT = 1,
    CIX_STATUS_INVALID_OPTIONS = 2,
    CIX_STATUS_OUTPUT_TOO_SMALL = 3,
    CIX_STATUS_CODEC_ERROR = 4,
    CIX_STATUS_PANIC = 5,
    CIX_STATUS_RESOURCE_LIMIT = 6
} cix_status;

/** Compression search profile stored in #cix_options_v1. */
typedef enum cix_profile {
    CIX_PROFILE_FAST = 1,
    CIX_PROFILE_DEFAULT = 2,
    CIX_PROFILE_BEST = 3
} cix_profile;

/** Append-only v1 context options. Set abi_version and struct_size before creation. */
typedef struct cix_options_v1 {
    uint32_t abi_version;
    uint32_t struct_size;
    uint32_t profile;
    uint32_t workers;
    uint64_t output_limit;
    uint64_t memory_limit;
} cix_options_v1;

/** Write valid v1 defaults to a writable complete #cix_options_v1 object. */
cix_status cix_options_v1_default(cix_options_v1 *out);

/** Create an opaque context. `options` must point to a readable prefix through
 * struct_size; v1 requires at least sizeof(cix_options_v1). On failure, a
 * writable out_context is set to NULL. Pass a successful context to exactly
 * one destroy call. */
cix_status cix_context_create(const cix_options_v1 *options, cix_context **out_context);
/** Destroy a context created by #cix_context_create; NULL is accepted. */
void cix_context_destroy(cix_context *context);

/**
 * Complete-buffer operations.  They are not incremental operations.
 * input may be NULL only when input_len is zero; output may be NULL only when
 * output_capacity is zero.  needed is required.  A successful call writes
 * needed bytes.  OUTPUT_TOO_SMALL writes the required count and does not write
 * output. Input, output, and needed storage must not overlap. CIX never
 * allocates an output buffer for the caller.
 */
/** Encode one complete input buffer into the caller-owned output buffer. */
cix_status cix_encode_buffer(cix_context *context,
                             const uint8_t *input, size_t input_len,
                             uint8_t *output, size_t output_capacity,
                             size_t *needed);
/** Decode one complete archive into the caller-owned output buffer. */
cix_status cix_decode_buffer(cix_context *context,
                             const uint8_t *input, size_t input_len,
                             uint8_t *output, size_t output_capacity,
                             size_t *needed);

/** Copy the context-owned diagnostic; needed includes its NUL terminator. */
cix_status cix_context_last_error(const cix_context *context,
                                  char *output, size_t output_capacity,
                                  size_t *needed);

/**
 * Contexts own independent immutable option snapshots and bounded diagnostics.
 * Calls on one context are serialized; distinct live contexts may be used
 * concurrently.  Destroying a context concurrently with any call using it is
 * invalid.  This v1 buffer ABI has no cancellation-handle ownership transfer,
 * no incremental API, and no process-RSS hard-cap guarantee.
 */

#define CIX_NATIVE_CAPABILITIES_ABI_VERSION_1 UINT32_C(1)
#define CIX_NATIVE_DECODE_CIXG1 (UINT64_C(1) << 0)
#define CIX_NATIVE_DECODE_CIXG2 (UINT64_C(1) << 1)
#define CIX_NATIVE_DECODE_CIXM5 (UINT64_C(1) << 2)
#define CIX_NATIVE_DECODE_CIXM6 (UINT64_C(1) << 3)
#define CIX_NATIVE_DECODE_CIXB1 (UINT64_C(1) << 4)
#define CIX_NATIVE_DECODE_CIXZ1 (UINT64_C(1) << 5)
#define CIX_NATIVE_PROCESS_FREE (UINT64_C(1) << 0)
#define CIX_NATIVE_HOST_SCHEDULED (UINT64_C(1) << 1)
#define CIX_NATIVE_COMPLETE_BUFFER (UINT64_C(1) << 2)
#define CIX_NATIVE_COOPERATIVE_BUDGETS (UINT64_C(1) << 3)
#define CIX_NATIVE_NO_C_DEADLINE_OPTION (UINT64_C(1) << 4)
#define CIX_NATIVE_NO_HARD_RSS_CAP (UINT64_C(1) << 5)
#define CIX_NATIVE_NO_FULL_ENGINE_FALLBACK (UINT64_C(1) << 6)
#define CIX_NATIVE_NO_C_CANCELLATION_OPTION (UINT64_C(1) << 7)

/** Capability layout version is independent of archive revisions and dependency
 * versions. Masks describe linked decoder families, not acceptance of every
 * variant, resource budget or malformed archive. CIXF1 is CIXM filename-footer
 * metadata, not a separate native entry magic; CIXW1/full-engine frames are not
 * advertised. standard_decode_formats uses bit (CIX_FORMAT_* - 1) from
 * cix_formats.h: gzip, zlib, deflate, bzip2, xz, zstd, brotli, LZ4 frame,
 * Snappy framed. Those selected-format operations are a separate buffer API.
 * workers defaults to one; hosts schedule independent calls/contexts.
 * Memory/output limits are admission checks, not OS RSS enforcement.
 * The cix.h/cix_formats.h buffer options expose no deadline/cancellation handle.
 * Rust NativeOptions can supply cooperative polling-point controls; no hard
 * deadline or force preemption is promised by this C descriptor. */
typedef struct cix_native_buffer_capabilities_v1 {
    uint32_t abi_version;
    uint32_t struct_size;
    uint64_t cix_decode_families;
    uint64_t standard_decode_formats;
    uint64_t execution_flags;
    uint32_t default_workers;
    uint32_t reserved;
} cix_native_buffer_capabilities_v1;

/** Write a deterministic v1 prefix for the linked library, without contexts,
 * input/provider/file/process work or full-engine discovery. out must point to
 * writable storage for the successful prefix and must not be concurrently
 * accessed. Unaligned storage is accepted. NULL or overflowing pointer/size
 * ranges return INVALID_ARGUMENT; unknown version returns INVALID_OPTIONS;
 * a short non-NULL buffer returns OUTPUT_TOO_SMALL. Failures write no bytes.
 * Larger buffers are accepted: only sizeof(v1) bytes are written, trailing
 * bytes remain untouched, and struct_size is the written prefix size.
 * Non-NULL dangling/unwritable pointers cannot be diagnosed by the C ABI. */
cix_status cix_native_buffer_capabilities_query(uint32_t abi_version,
                                               void *out, size_t out_size);

#ifdef __cplusplus
}
#endif

#endif /* CIX_H */
