// SPDX-License-Identifier: MIT
#ifndef CIX_LIBARCHIVE_C_H
#define CIX_LIBARCHIVE_C_H
#include <cix.h>
#include <stddef.h>
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif
#define CIX_LA_ABI_V1 UINT32_C(1)
struct archive;
typedef struct cix_la_handle cix_la_handle;
typedef enum cix_la_status {
    CIX_LA_OK=0, CIX_LA_INVALID_ARGUMENT=1, CIX_LA_RESOURCE_ERROR=2,
    CIX_LA_NATIVE_ERROR=3, CIX_LA_CALLBACK_ERROR=4, CIX_LA_ARCHIVE_ERROR=5,
    CIX_LA_BRIDGE_ERROR=6, CIX_LA_INTERNAL_ERROR=7
} cix_la_status;
typedef struct cix_la_limits_v1 {
    uint32_t abi_version; size_t struct_size;
    uint64_t input_bytes; uint64_t output_bytes;
} cix_la_limits_v1;
typedef struct cix_la_error_v1 {
    uint32_t abi_version; size_t struct_size;
    cix_la_status status; cix_status native_status;
    int archive_status; int callback_code; char message[256];
} cix_la_error_v1;
typedef struct cix_la_counts_v1 {
    uint32_t abi_version; size_t struct_size;
    uint64_t input_bytes; uint64_t output_bytes;
} cix_la_counts_v1;
/* Zero callback status means success with a bounded count. Nonzero status is
 * preserved as callback_code. Read count zero is permanent EOF; write must
 * progress. Callback/context lifetime extends through archive_free. */
typedef int (*cix_la_read_fn)(void *,uint8_t *,size_t,size_t *);
typedef int (*cix_la_write_fn)(void *,const uint8_t *,size_t,size_t *);
cix_la_status cix_la_encoder_create(const cix_options_v1 *,const cix_la_limits_v1 *,
    cix_la_write_fn,void *,cix_la_handle **,cix_la_error_v1 *);
cix_la_status cix_la_decoder_create(const cix_options_v1 *,const cix_la_limits_v1 *,
    cix_la_read_fn,void *,cix_la_handle **,cix_la_error_v1 *);
cix_la_status cix_la_open(cix_la_handle *,struct archive *);
/* Check every failing libarchive operation; captures native/callback failure
 * before falling back to the exact library error status. Zero is success. */
cix_la_status cix_la_check_archive_result(cix_la_handle *,int actual_status);
cix_la_status cix_la_encoder_finish(cix_la_handle *,int actual_close_status);
cix_la_status cix_la_decoder_complete(cix_la_handle *,int actual_eof_status);
cix_la_status cix_la_get_error(const cix_la_handle *,cix_la_error_v1 *);
cix_la_status cix_la_get_counts(const cix_la_handle *,cix_la_counts_v1 *);
/* Free libarchive first. Destroy never finishes and accepts NULL. */
void cix_la_destroy(cix_la_handle *);
#ifdef __cplusplus
}
#endif
#endif
