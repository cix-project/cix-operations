/* Independent public C ABI archive restoration check, CIX-256 / RC36. */
#include <cix.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define LIMIT (1024u * 1024u)
static int read_file(const char *path, unsigned char **data, size_t *size) {
    FILE *f = fopen(path, "rb");
    if (!f) return 0;
    *data = malloc(LIMIT + 1u);
    if (!*data) { fclose(f); return 0; }
    *size = fread(*data, 1, LIMIT + 1u, f);
    int ok = !ferror(f) && *size <= LIMIT;
    if (fclose(f) != 0) ok = 0;
    if (!ok) { free(*data); *data = NULL; }
    return ok;
}
int main(int argc, char **argv) {
    if (argc != 3) { fprintf(stderr, "usage: cdecode ARCHIVE EXPECTED_INPUT\n"); return 2; }
    unsigned char *archive = NULL, *expected = NULL, *output = NULL;
    size_t archive_size = 0, expected_size = 0, needed = 0, written = 0;
    cix_context *ctx = NULL;
    int result = 1;
    cix_options_v1 opts;
    if (!read_file(argv[1], &archive, &archive_size) || !read_file(argv[2], &expected, &expected_size)) goto done;
    if (cix_options_v1_default(&opts) != CIX_STATUS_OK) goto done;
    opts.profile = CIX_PROFILE_FAST;
    opts.workers = 1;
    opts.output_limit = LIMIT;
    opts.memory_limit = 64u * 1024u * 1024u;
    if (cix_context_create(&opts, &ctx) != CIX_STATUS_OK || !ctx) goto done;
    cix_status status = cix_decode_buffer(ctx, archive, archive_size, NULL, 0, &needed);
    if ((status != CIX_STATUS_OUTPUT_TOO_SMALL && status != CIX_STATUS_OK) || needed > LIMIT || needed != expected_size) goto done;
    /* A zero-sized restoration exercises the ABI's NULL/zero output contract. */
    if (needed) { output = malloc(needed); if (!output) goto done; }
    if (cix_decode_buffer(ctx, archive, archive_size, output, needed, &written) != CIX_STATUS_OK || written != expected_size) goto done;
    if (written && memcmp(output, expected, written) != 0) goto done;
    printf("PASS C ABI exact restoration %s bytes=%zu\n", argv[1], written);
    /* Linux qualification evidence: actual mappings of this fresh decoder. */
    FILE *maps = fopen("/proc/self/maps", "r");
    if (!maps) goto done;
    char line[4096];
    while (fgets(line, sizeof line, maps)) fputs(line, stdout);
    int maps_ok = !ferror(maps);
    if (fclose(maps) != 0 || !maps_ok) goto done;
    result = 0;
done:
    if (result) fprintf(stderr, "FAIL C ABI restoration %s\n", argv[1]);
    cix_context_destroy(ctx);
    free(output); free(expected); free(archive);
    return result;
}
