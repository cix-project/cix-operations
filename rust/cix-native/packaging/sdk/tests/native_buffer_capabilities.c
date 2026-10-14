#include "cix.h"
#include "cix_formats.h"
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#define CHECK(x) do { if (!(x)) return __LINE__; } while (0)
_Static_assert(sizeof(cix_native_buffer_capabilities_v1)==40,"v1 size");
_Static_assert(offsetof(cix_native_buffer_capabilities_v1,cix_decode_families)==8,"container offset");
_Static_assert(offsetof(cix_native_buffer_capabilities_v1,standard_decode_formats)==16,"standard offset");
_Static_assert(offsetof(cix_native_buffer_capabilities_v1,execution_flags)==24,"flags offset");
_Static_assert(offsetof(cix_native_buffer_capabilities_v1,default_workers)==32,"workers offset");
int main(void) {
    unsigned char b[50], saved[50];
    cix_native_buffer_capabilities_v1 v;
    memset(b,0xa5,sizeof b); memcpy(saved,b,sizeof b);
    CHECK(cix_native_buffer_capabilities_query(1,NULL,40)==CIX_STATUS_INVALID_ARGUMENT);
    CHECK(cix_native_buffer_capabilities_query(99,b,sizeof b)==CIX_STATUS_INVALID_OPTIONS);
    CHECK(memcmp(b,saved,sizeof b)==0);
    CHECK(cix_native_buffer_capabilities_query(1,b,39)==CIX_STATUS_OUTPUT_TOO_SMALL);
    CHECK(memcmp(b,saved,sizeof b)==0);
    CHECK(cix_native_buffer_capabilities_query(1,b,SIZE_MAX)==CIX_STATUS_INVALID_ARGUMENT);
    CHECK(memcmp(b,saved,sizeof b)==0);
    CHECK(cix_native_buffer_capabilities_query(1,b+1,48)==CIX_STATUS_OK);
    memcpy(&v,b+1,sizeof v);
    CHECK(b[0]==0xa5 && memcmp(b+41,saved+41,9)==0);
    CHECK(v.abi_version==1 && v.struct_size==40 && v.default_workers==1 && v.reserved==0);
    CHECK(v.cix_decode_families==(CIX_NATIVE_DECODE_CIXG1|CIX_NATIVE_DECODE_CIXG2|CIX_NATIVE_DECODE_CIXM5|CIX_NATIVE_DECODE_CIXM6|CIX_NATIVE_DECODE_CIXB1|CIX_NATIVE_DECODE_CIXZ1));
    CHECK(v.standard_decode_formats==UINT64_C(0x1ff));
    CHECK(v.execution_flags==(CIX_NATIVE_PROCESS_FREE|CIX_NATIVE_HOST_SCHEDULED|CIX_NATIVE_COMPLETE_BUFFER|CIX_NATIVE_COOPERATIVE_BUDGETS|CIX_NATIVE_NO_C_DEADLINE_OPTION|CIX_NATIVE_NO_HARD_RSS_CAP|CIX_NATIVE_NO_FULL_ENGINE_FALLBACK|CIX_NATIVE_NO_C_CANCELLATION_OPTION));
    for (unsigned i=0;i<8;i++) {
        cix_native_buffer_capabilities_v1 again;
        CHECK(cix_native_buffer_capabilities_query(1,&again,sizeof again)==CIX_STATUS_OK);
        CHECK(memcmp(&v,&again,sizeof v)==0);
    }
    puts("native_buffer_capabilities_v1: PASS layout scope errors unaligned deterministic");
    return 0;
}
