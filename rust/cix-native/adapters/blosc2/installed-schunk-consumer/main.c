/* Independent persisted SChunk consumer; C-Blosc2 3.3.2 public APIs only. */
#include "cix_blosc2_adapter.h"
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <sys/stat.h>
#ifndef CIX_SCHUNK_CODEC_ID
#error Explicit local experimental codec ID required
#endif
#define CHUNK_BYTES 65536
#define CHUNKS 3
#define SCHEMA "cix-consumer-v1"
static const int order[CHUNKS] = {2, 0, 1};
static void fixture(int index, uint8_t *out) {
  uint32_t x = UINT32_C(0x6a09e667);
  for (size_t i = 0; i < CHUNK_BYTES; ++i) {
    if (index == 0) out[i] = (uint8_t)(i % 17);
    else if (index == 2) out[i] = (uint8_t)((i / 128) % 251);
    else { x ^= x << 13; x ^= x >> 17; x ^= x << 5; out[i] = (uint8_t)x; }
  }
}
static void providers(void) {
#ifdef __linux__
  FILE *f = fopen("/proc/self/maps", "r");
  char line[4096];
  if (!f) return;
  while (fgets(line, sizeof(line), f)) if (strchr(line, '/')) fputs(line, stdout);
  fclose(f);
#endif
}
static int schema_ok(blosc2_schunk *s) {
  uint8_t *v = NULL; int32_t n = 0;
  int rc = blosc2_meta_get(s, SCHEMA, &v, &n);
  int ok = rc >= 0 && n == 2 && v[0] == 1 && v[1] == CIX_BLOSC2_ADAPTER_CODEC_VERSION;
  free(v); return ok;
}
static int produce(const char *path, int schema_version, int bad_meta) {
  struct stat st;
  if (stat(path, &st) == 0) { fprintf(stderr, "refuse existing output\n"); return 1; }
  blosc2_cparams cp = BLOSC2_CPARAMS_DEFAULTS;
  blosc2_dparams dp = BLOSC2_DPARAMS_DEFAULTS;
  blosc2_storage storage = BLOSC2_STORAGE_DEFAULTS;
  cp.compcode = CIX_SCHUNK_CODEC_ID;
  cp.compcode_meta = bad_meta ? 2 : CIX_BLOSC2_ADAPTER_METADATA_V1;
  cp.clevel = 5; cp.typesize = 1; cp.blocksize = CHUNK_BYTES; cp.nthreads = 1;
  memset(cp.filters, 0, sizeof(cp.filters)); dp.nthreads = 1;
  storage.contiguous = true; storage.urlpath = (char *)path;
  storage.cparams = &cp; storage.dparams = &dp;
  blosc2_schunk *s = blosc2_schunk_new(&storage);
  if (!s) return 1;
  uint8_t schema[2] = {(uint8_t)schema_version, CIX_BLOSC2_ADAPTER_CODEC_VERSION};
  uint8_t input[CHUNK_BYTES]; int result = 1;
  if (blosc2_meta_add(s, SCHEMA, schema, 2) < 0) goto done;
  for (int i = 0; i < CHUNKS; ++i) {
    fixture(i, input);
    int64_t added = blosc2_schunk_append_buffer(s, input, CHUNK_BYTES);
    if (bad_meta) {
      /* Negative encoder return must be a host error, not a successful raw fallback. */
      if (added < 0) { puts("unsupported adapter metadata refused"); result = 0; }
      goto done;
    }
    if (added != i + 1) goto done;
  }
  printf("persisted nchunks=%" PRId64 " nbytes=%" PRId64 " cbytes=%" PRId64 "\n", s->nchunks, s->nbytes, s->cbytes);
  result = 0;
done:
  if (blosc2_schunk_free(s) < 0) result = 1;
  return result;
}
static int read_store(const char *path, int absent) {
  blosc2_schunk *s = blosc2_schunk_open(path);
  if (!s) return 1;
  int result = 1;
  uint8_t expected[CHUNK_BYTES], restored[CHUNK_BYTES];
  int coded = 0, raw = 0;
  if (!schema_ok(s) || s->compcode != CIX_SCHUNK_CODEC_ID ||
      s->compcode_meta != CIX_BLOSC2_ADAPTER_METADATA_V1 || s->nchunks != CHUNKS ||
      s->nbytes != (int64_t)CHUNKS * CHUNK_BYTES || s->chunksize != CHUNK_BYTES) goto done;
  printf("stored schunk_version=%u codec=%u metadata=%u chunks=%" PRId64 "\n", s->version, s->compcode, s->compcode_meta, s->nchunks);
  for (int k = 0; k < CHUNKS; ++k) {
    int i = order[k]; uint8_t *chunk = NULL; bool needs_free = false;
    int bytes = blosc2_schunk_get_chunk(s, i, &chunk, &needs_free);
    int32_t nbytes = 0, cbytes = 0, blocksize = 0; size_t typesize = 0; int flags = 0;
    int version = 0, codec_version = 0;
    if (bytes <= 0 || !chunk) { if (needs_free) free(chunk); goto done; }
    int sizes_rc = blosc2_cbuffer_sizes(chunk, &nbytes, &cbytes, &blocksize);
    blosc1_cbuffer_metainfo(chunk, &typesize, &flags);
    blosc2_cbuffer_versions(chunk, &version, &codec_version);
    int is_raw = (flags & BLOSC_MEMCPYED) != 0;
    printf("chunk=%d nbytes=%d cbytes=%d blocksize=%d typesize=%zu raw=%d format=%d codec_version=%d\n", i, nbytes, cbytes, blocksize, typesize, is_raw, version, codec_version);
    if (needs_free) free(chunk);
    if (sizes_rc < 0 || nbytes != CHUNK_BYTES || cbytes != bytes || typesize != 1 || blocksize > CHUNK_BYTES) goto done;
    fixture(i, expected);
    int got = blosc2_schunk_decompress_chunk(s, i, restored, CHUNK_BYTES);
    if (absent && !is_raw) {
      if (got >= 0) goto done;
      ++coded; printf("absent codec refused chunk=%d code=%d\n", i, got);
    } else {
      if (got != CHUNK_BYTES || memcmp(expected, restored, CHUNK_BYTES)) goto done;
      if (is_raw) ++raw; else ++coded;
    }
    if (!absent && blosc2_schunk_decompress_chunk(s, i, restored, CHUNK_BYTES - 1) >= 0) goto done;
  }
  if (coded == 0 || raw == 0) goto done;
  if (!absent && blosc2_schunk_decompress_chunk(s, CHUNKS, restored, CHUNK_BYTES) >= 0) goto done;
  printf("%s coded=%d raw=%d; exact random access and bounds accepted\n", absent ? "unregistered" : "registered", coded, raw);
  result = 0;
done:
  blosc2_schunk_free(s); return result;
}
int main(int argc, char **argv) {
  if (argc != 3) { fprintf(stderr, "usage: %s produce|read|absent|bad-schema|bad-metadata STORE\n", argv[0]); return 2; }
  if (strcmp(blosc2_get_version_string(), "3.3.2") || strcmp(BLOSC2_VERSION_STRING, "3.3.2")) return 1;
  int absent = !strcmp(argv[1], "absent");
  blosc2_init(); providers();
  if (!absent && cix_blosc2_register() < 0) { blosc2_destroy(); return 1; }
  int rc;
  if (!strcmp(argv[1], "produce")) rc = produce(argv[2], 1, 0);
  else if (!strcmp(argv[1], "bad-schema")) rc = produce(argv[2], 2, 0);
  else if (!strcmp(argv[1], "bad-metadata")) rc = produce(argv[2], 1, 1);
  else if (!strcmp(argv[1], "read") || absent) rc = read_store(argv[2], absent);
  else rc = 2;
  blosc2_destroy(); return rc;
}
