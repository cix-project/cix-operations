// SPDX-License-Identifier: MIT
/* Five-chunk persisted middle replacement; installed providers only. */
#define _POSIX_C_SOURCE 200809L
#include "cix_blosc2_adapter.h"
#include <errno.h>
#include <inttypes.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>

#ifndef CIX_SCHUNK_CODEC_ID
#error Explicit local experimental codec ID required
#endif
#if CIX_SCHUNK_CODEC_ID != 240
#error This private qualification consumer requires local codec ID 240
#endif

#define CHUNK_BYTES 32768
#define CHUNKS 5
#define MANIFEST_BYTES (4 + CHUNKS * 36)
#define SCHEMA "cix-update-consumer-v1"
static const int restore_order[CHUNKS] = {0, 4, 2, 1, 3};

typedef struct {
  uint8_t *data;                 /* Always owned by this consumer. */
  int bytes;
  int32_t nbytes, blocksize;
  size_t typesize;
  int format_version, codec_version;
  bool raw;
  uint8_t digest[32];
} chunk_blob;

/* Local, one-shot SHA-256: no extra shared library or provider. */
static const uint32_t sha_k[64] = {
  0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
  0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
  0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
  0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
  0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
  0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
  0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
  0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2
};
static uint32_t ror32(uint32_t x, unsigned n) {
  return (x >> n) | (x << (32u - n));
}
static uint32_t get32be(const uint8_t *p) {
  return ((uint32_t)p[0] << 24) | ((uint32_t)p[1] << 16) |
         ((uint32_t)p[2] << 8) | (uint32_t)p[3];
}
static void put32be(uint8_t *p, uint32_t x) {
  p[0] = (uint8_t)(x >> 24); p[1] = (uint8_t)(x >> 16);
  p[2] = (uint8_t)(x >> 8); p[3] = (uint8_t)x;
}
static void sha_block(uint32_t h[8], const uint8_t block[64]) {
  uint32_t w[64];
  for (unsigned i = 0; i < 16; ++i) w[i] = get32be(block + i * 4);
  for (unsigned i = 16; i < 64; ++i) {
    uint32_t s0 = ror32(w[i-15],7) ^ ror32(w[i-15],18) ^ (w[i-15] >> 3);
    uint32_t s1 = ror32(w[i-2],17) ^ ror32(w[i-2],19) ^ (w[i-2] >> 10);
    w[i] = w[i-16] + s0 + w[i-7] + s1;
  }
  uint32_t a=h[0],b=h[1],c=h[2],d=h[3],e=h[4],f=h[5],g=h[6],v=h[7];
  for (unsigned i = 0; i < 64; ++i) {
    uint32_t s1 = ror32(e,6) ^ ror32(e,11) ^ ror32(e,25);
    uint32_t ch = (e & f) ^ (~e & g);
    uint32_t t1 = v + s1 + ch + sha_k[i] + w[i];
    uint32_t s0 = ror32(a,2) ^ ror32(a,13) ^ ror32(a,22);
    uint32_t maj = (a & b) ^ (a & c) ^ (b & c);
    uint32_t t2 = s0 + maj;
    v=g; g=f; f=e; e=d+t1; d=c; c=b; b=a; a=t1+t2;
  }
  h[0]+=a; h[1]+=b; h[2]+=c; h[3]+=d;
  h[4]+=e; h[5]+=f; h[6]+=g; h[7]+=v;
}
static void sha256(const uint8_t *data, size_t bytes, uint8_t digest[32]) {
  uint32_t h[8] = {
    0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,
    0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19
  };
  uint64_t bits = (uint64_t)bytes * UINT64_C(8);
  while (bytes >= 64) {
    sha_block(h, data); data += 64; bytes -= 64;
  }
  uint8_t tail[64] = {0};
  if (bytes) memcpy(tail, data, bytes);
  tail[bytes] = 0x80;
  if (bytes >= 56) {
    sha_block(h, tail);
    memset(tail, 0, sizeof(tail));
  }
  for (unsigned i = 0; i < 8; ++i)
    tail[63-i] = (uint8_t)(bits >> (i * 8));
  sha_block(h, tail);
  for (unsigned i = 0; i < 8; ++i) put32be(digest + i * 4, h[i]);
}
static void digest_hex(const uint8_t digest[32], char out[65]) {
  static const char digits[] = "0123456789abcdef";
  for (unsigned i = 0; i < 32; ++i) {
    out[i*2] = digits[digest[i] >> 4];
    out[i*2+1] = digits[digest[i] & 15];
  }
  out[64] = '\0';
}
static int sha_selftest(void) {
  static const char *inputs[] = {
    "", "abc", "abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq"
  };
  static const char *expected[] = {
    "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
    "248d6a61d20638b8e5c026930c3e6039a33ce45964ff2167f6ecedd419db06c1"
  };
  for (unsigned i = 0; i < 3; ++i) {
    uint8_t digest[32]; char hex[65];
    sha256((const uint8_t *)inputs[i], strlen(inputs[i]), digest);
    digest_hex(digest, hex);
    if (strcmp(hex, expected[i])) return 1;
  }
  return 0;
}

static void fixture(int index, bool replaced, uint8_t out[CHUNK_BYTES]) {
  uint32_t x = UINT32_C(0x6a09e667);
  for (size_t i = 0; i < CHUNK_BYTES; ++i) {
    if (index == 2 && !replaced) {
      x ^= x << 13; x ^= x >> 17; x ^= x << 5;
      out[i] = (uint8_t)x;
    } else if (index == 2) out[i] = (uint8_t)((i / 64) % 29);
    else if (index == 0) out[i] = (uint8_t)(i % 17);
    else if (index == 1) out[i] = (uint8_t)((i / 32) % 31);
    else if (index == 3) out[i] = (uint8_t)(i % 29);
    else out[i] = (uint8_t)((i / 128) % 251);
  }
}
static blosc2_cparams cparams(bool raw) {
  blosc2_cparams cp = BLOSC2_CPARAMS_DEFAULTS;
  cp.compcode = CIX_SCHUNK_CODEC_ID;
  cp.compcode_meta = CIX_BLOSC2_ADAPTER_METADATA_V1;
  cp.clevel = raw ? 0 : 5;
  cp.typesize = 1; cp.blocksize = CHUNK_BYTES; cp.nthreads = 1;
  cp.splitmode = BLOSC_NEVER_SPLIT;
  memset(cp.filters, 0, sizeof(cp.filters));
  memset(cp.filters_meta, 0, sizeof(cp.filters_meta));
  return cp;
}
static blosc2_context *create_cctx(bool raw) {
  blosc2_cparams wanted = cparams(raw), actual;
  blosc2_context *ctx = blosc2_create_cctx(wanted);
  if (!ctx) return NULL;
  if (blosc2_ctx_get_cparams(ctx, &actual) < 0 ||
      actual.compcode != wanted.compcode ||
      actual.compcode_meta != wanted.compcode_meta ||
      actual.clevel != wanted.clevel || actual.typesize != 1 ||
      actual.blocksize != CHUNK_BYTES || actual.nthreads != 1 ||
      actual.splitmode != BLOSC_NEVER_SPLIT ||
      memcmp(actual.filters, wanted.filters, sizeof(actual.filters)) ||
      memcmp(actual.filters_meta, wanted.filters_meta, sizeof(actual.filters_meta))) {
    fprintf(stderr, "compression parameters differ from the consumer contract\n");
    blosc2_free_ctx(ctx); return NULL;
  }
  return ctx;
}
static void free_chunk_blob(chunk_blob *b) {
  free(b->data); memset(b, 0, sizeof(*b));
}
static int inspect_chunk_blob(chunk_blob *b) {
  int32_t cbytes = 0; int flags = 0;
  if (!b->data || b->bytes < BLOSC_EXTENDED_HEADER_LENGTH ||
      b->bytes > CHUNK_BYTES + BLOSC2_MAX_OVERHEAD) return 1;
  if (blosc2_cbuffer_sizes(b->data, &b->nbytes, &cbytes, &b->blocksize) < 0)
    return 1;
  blosc1_cbuffer_metainfo(b->data, &b->typesize, &flags);
  blosc2_cbuffer_versions(b->data, &b->format_version, &b->codec_version);
  b->raw = (flags & BLOSC_MEMCPYED) != 0;
  if (b->nbytes != CHUNK_BYTES || cbytes != b->bytes ||
      b->typesize != 1 || b->blocksize <= 0 || b->blocksize > CHUNK_BYTES ||
      b->format_version <= 0 || b->format_version > BLOSC2_VERSION_FORMAT)
    return 1;
  sha256(b->data, (size_t)b->bytes, b->digest);
  return 0;
}
static int get_chunk_blob(blosc2_schunk *s, int index, chunk_blob *b) {
  uint8_t *p = NULL; bool needs_free = false;
  memset(b, 0, sizeof(*b));
  int bytes = blosc2_schunk_get_chunk(s, index, &p, &needs_free);
  if (bytes < BLOSC_EXTENDED_HEADER_LENGTH ||
      bytes > CHUNK_BYTES + BLOSC2_MAX_OVERHEAD || !p) {
    if (needs_free) free(p);
    return 1;
  }
  if (needs_free) b->data = p;
  else {
    b->data = malloc((size_t)bytes);
    if (!b->data) return 1;
    memcpy(b->data, p, (size_t)bytes);
  }
  b->bytes = bytes;
  if (inspect_chunk_blob(b)) { free_chunk_blob(b); return 1; }
  return 0;
}
static int valid_schunk(blosc2_schunk *s) {
  return s && s->storage && s->storage->urlpath &&
         s->storage->contiguous &&
         s->compcode == CIX_SCHUNK_CODEC_ID &&
         s->compcode_meta == CIX_BLOSC2_ADAPTER_METADATA_V1 &&
         s->typesize == 1 && s->nchunks == CHUNKS &&
         s->nbytes == (int64_t)CHUNKS * CHUNK_BYTES &&
         s->chunksize == CHUNK_BYTES;
}
/* The immutable metalayer stores version/codec/meta/codec-version, followed
   by five big-endian serialized lengths and their 32-byte SHA-256 values. */
static int load_manifest(blosc2_schunk *s, uint8_t out[MANIFEST_BYTES]) {
  uint8_t *p = NULL; int32_t bytes = 0;
  int rc = blosc2_meta_get(s, SCHEMA, &p, &bytes);
  int result = 1;
  if (rc < 0 || !p || bytes != MANIFEST_BYTES ||
      p[0] != 1 || p[1] != CIX_SCHUNK_CODEC_ID ||
      p[2] != CIX_BLOSC2_ADAPTER_METADATA_V1 ||
      p[3] != CIX_BLOSC2_ADAPTER_CODEC_VERSION) goto done;
  for (int i = 0; i < CHUNKS; ++i) {
    uint32_t n = get32be(p + 4 + i * 36);
    if (n < BLOSC_EXTENDED_HEADER_LENGTH ||
        n > CHUNK_BYTES + BLOSC2_MAX_OVERHEAD) goto done;
  }
  memcpy(out, p, MANIFEST_BYTES); result = 0;
done:
  free(p); return result;
}
static int verify_store(blosc2_schunk *s,
                        const uint8_t manifest[MANIFEST_BYTES], bool updated,
                        const chunk_blob before[CHUNKS],
                        const uint8_t expected_new_digest[32]) {
  if (!valid_schunk(s)) return 1;
  printf("state=%s schunk_version=%u codec=%u metadata=%u nchunks=%" PRId64
         " nbytes=%" PRId64 " cbytes=%" PRId64 "\n",
         updated ? "updated" : "original", s->version, s->compcode,
         s->compcode_meta, s->nchunks, s->nbytes, s->cbytes);
  uint8_t expected[CHUNK_BYTES], restored[CHUNK_BYTES];
  for (int k = 0; k < CHUNKS; ++k) {
    int i = restore_order[k]; chunk_blob b = {0};
    int result = 1;
    if (get_chunk_blob(s, i, &b)) return 1;
    const uint8_t *entry = manifest + 4 + i * 36;
    bool should_raw = i == 2 && !updated;
    if (b.raw != should_raw ||
        (!b.raw && b.codec_version != CIX_BLOSC2_ADAPTER_CODEC_VERSION))
      goto chunk_done;
    if (i != 2 || !updated) {
      if ((uint32_t)b.bytes != get32be(entry) ||
          memcmp(b.digest, entry + 4, 32)) goto chunk_done;
    } else {
      if (!memcmp(b.digest, entry + 4, 32)) goto chunk_done;
      if (expected_new_digest && memcmp(b.digest, expected_new_digest, 32))
        goto chunk_done;
    }
    if (before && i != 2 &&
        (b.bytes != before[i].bytes ||
         memcmp(b.data, before[i].data, (size_t)b.bytes) ||
         memcmp(b.digest, before[i].digest, 32))) goto chunk_done;
    fixture(i, updated && i == 2, expected);
    int got = blosc2_schunk_decompress_chunk(s, i, restored, CHUNK_BYTES);
    if (got != CHUNK_BYTES || memcmp(expected, restored, CHUNK_BYTES))
      goto chunk_done;
    char serialized_hex[65], payload_hex[65]; uint8_t payload_digest[32];
    digest_hex(b.digest, serialized_hex);
    sha256(restored, CHUNK_BYTES, payload_digest);
    digest_hex(payload_digest, payload_hex);
    printf("chunk=%d raw=%d nbytes=%d cbytes=%d blocksize=%d typesize=%zu "
           "format=%d codec_version=%d serialized_sha256=%s payload_sha256=%s\n",
           i, b.raw, b.nbytes, b.bytes, b.blocksize, b.typesize,
           b.format_version, b.codec_version, serialized_hex, payload_hex);
    result = 0;
chunk_done:
    free_chunk_blob(&b);
    if (result) { fprintf(stderr, "verification failed at chunk %d\n", i); return 1; }
  }
  return 0;
}

static int prepare_store(const char *path) {
  struct stat st;
  if (lstat(path, &st) == 0 || errno != ENOENT) {
    fprintf(stderr, "refuse existing or inaccessible output\n"); return 1;
  }
  blosc2_schunk *s = NULL;
  blosc2_context *coded = NULL, *raw = NULL;
  chunk_blob chunk = {0};
  uint8_t manifest[MANIFEST_BYTES] = {
    1, CIX_SCHUNK_CODEC_ID, CIX_BLOSC2_ADAPTER_METADATA_V1,
    CIX_BLOSC2_ADAPTER_CODEC_VERSION
  };
  uint8_t payload[CHUNK_BYTES];
  int result = 1;
  const char *stage = "create compression contexts";
  coded = create_cctx(false); raw = create_cctx(true);
  if (!coded || !raw) goto done;
  blosc2_cparams cp = cparams(false);
  blosc2_dparams dp = BLOSC2_DPARAMS_DEFAULTS;
  blosc2_storage storage = BLOSC2_STORAGE_DEFAULTS;
  dp.nthreads = 1; dp.typesize = 1;
  storage.contiguous = true; storage.urlpath = (char *)path;
  storage.cparams = &cp; storage.dparams = &dp;
  stage = "create new owned five-chunk store";
  s = blosc2_schunk_new(&storage);
  if (!s) goto done;
  stage = "reserve fixed-size baseline metalayer in empty store";
  if (blosc2_meta_add(s, SCHEMA, manifest, MANIFEST_BYTES) < 0) goto done;
  for (int i = 0; i < CHUNKS; ++i) {
    stage = "encode and append fixture chunk";
    fixture(i, false, payload);
    chunk.data = malloc(CHUNK_BYTES + BLOSC2_MAX_OVERHEAD);
    if (!chunk.data) goto done;
    chunk.bytes = blosc2_compress_ctx(
        i == 2 ? raw : coded, payload, CHUNK_BYTES, chunk.data,
        CHUNK_BYTES + BLOSC2_MAX_OVERHEAD);
    if (chunk.bytes <= 0 || inspect_chunk_blob(&chunk) ||
        chunk.raw != (i == 2) ||
        (!chunk.raw && chunk.codec_version != CIX_BLOSC2_ADAPTER_CODEC_VERSION))
      goto done;
    uint8_t *entry = manifest + 4 + i * 36;
    put32be(entry, (uint32_t)chunk.bytes);
    memcpy(entry + 4, chunk.digest, 32);
    if (blosc2_schunk_append_chunk(s, chunk.data, true) != i + 1) goto done;
    free_chunk_blob(&chunk);
  }
  stage = "finalize fixed-size serialized baseline";
  if (blosc2_meta_update(s, SCHEMA, manifest, MANIFEST_BYTES) < 0) goto done;
  stage = "close new fixture";
  int close_rc = blosc2_schunk_free(s); s = NULL;
  if (close_rc != 0) goto done;
  stage = "fresh reopen of initial raw-index-2 fixture";
  s = blosc2_schunk_open(path);
  uint8_t persisted_manifest[MANIFEST_BYTES];
  if (!s || load_manifest(s, persisted_manifest) ||
      memcmp(manifest, persisted_manifest, MANIFEST_BYTES) ||
      verify_store(s, manifest, false, NULL, NULL)) goto done;
  result = 0;
done:
  if (result) fprintf(stderr, "prepare failed: %s\n", stage);
  free_chunk_blob(&chunk);
  if (coded) blosc2_free_ctx(coded);
  if (raw) blosc2_free_ctx(raw);
  if (s && blosc2_schunk_free(s) != 0) result = 1;
  return result;                 /* Preserve partial owned output on failure. */
}

static int update_store(const char *path) {
  blosc2_schunk *s = NULL;
  blosc2_context *cctx = NULL;
  chunk_blob before[CHUNKS] = {{0}};
  chunk_blob replacement = {0};
  uint8_t manifest[MANIFEST_BYTES];
  uint8_t payload[CHUNK_BYTES], new_digest[32];
  int result = 1;
  const char *stage = "open original store";
  s = blosc2_schunk_open(path);
  if (!s) goto done;
  stage = "load immutable baseline";
  if (load_manifest(s, manifest) ||
      verify_store(s, manifest, false, NULL, NULL)) goto done;
  stage = "snapshot five serialized chunks";
  for (int i = 0; i < CHUNKS; ++i) {
    if (get_chunk_blob(s, i, &before[i])) goto done;
  }
  stage = "construct a distinct replacement payload";
  fixture(2, true, payload);
  uint8_t original[CHUNK_BYTES];
  fixture(2, false, original);
  if (!memcmp(original, payload, CHUNK_BYTES)) goto done;
  stage = "create registered CIX compression context";
  cctx = create_cctx(false);
  if (!cctx) goto done;
  replacement.data = malloc(CHUNK_BYTES + BLOSC2_MAX_OVERHEAD);
  if (!replacement.data) goto done;
  stage = "encode replacement through registered CIX codec";
  replacement.bytes = blosc2_compress_ctx(
      cctx, payload, CHUNK_BYTES, replacement.data,
      CHUNK_BYTES + BLOSC2_MAX_OVERHEAD);
  if (replacement.bytes <= 0 ||
      inspect_chunk_blob(&replacement) || replacement.raw ||
      replacement.codec_version != CIX_BLOSC2_ADAPTER_CODEC_VERSION)
    goto done;
  memcpy(new_digest, replacement.digest, sizeof(new_digest));
  stage = "public middle-chunk replacement, copy=true";
  int64_t count = blosc2_schunk_update_chunk(
      s, INT64_C(2), replacement.data, true);
  if (count != CHUNKS) {
    fprintf(stderr, "update_chunk returned %" PRId64 "\n", count);
    goto done;
  }
  /* copy=true leaves the caller's buffer owned by this consumer. */
  free_chunk_blob(&replacement);
  blosc2_free_ctx(cctx);
  cctx = NULL;
  stage = "close updated persisted handle";
  int close_rc = blosc2_schunk_free(s);
  s = NULL;
  if (close_rc != 0) goto done;
  stage = "fresh reopen of updated persisted store";
  s = blosc2_schunk_open(path);
  if (!s) goto done;
  uint8_t reopened_manifest[MANIFEST_BYTES];
  stage = "immutable baseline survives replacement";
  if (load_manifest(s, reopened_manifest) ||
      memcmp(manifest, reopened_manifest, MANIFEST_BYTES)) goto done;
  stage = "restore 0,4,2,1,3 and verify serialized custody";
  if (verify_store(s, manifest, true, before, new_digest)) goto done;
  result = 0;
done:
  if (result) fprintf(stderr, "update failed: %s\n", stage);
  free_chunk_blob(&replacement);
  for (int i = 0; i < CHUNKS; ++i) free_chunk_blob(&before[i]);
  if (cctx) blosc2_free_ctx(cctx);
  if (s && blosc2_schunk_free(s) != 0) result = 1;
  return result;
}

static int read_store(const char *path) {
  blosc2_schunk *s = blosc2_schunk_open(path);
  if (!s) return 1;
  uint8_t manifest[MANIFEST_BYTES];
  int result = load_manifest(s, manifest);
  if (!result) result = verify_store(s, manifest, true, NULL, NULL);
  if (blosc2_schunk_free(s) != 0) result = 1;
  return result;
}
static int providers(void) {
  FILE *f = fopen("/proc/self/maps", "r");
  if (!f) return 1;
  char line[4096]; int result = 0;
  fputs("provider_maps_begin\n", stderr);
  while (fgets(line, sizeof(line), f))
    if (strchr(line, '/')) fputs(line, stderr);
  if (ferror(f)) result = 1;
  if (fclose(f) != 0) result = 1;
  fputs("provider_maps_end\n", stderr);
  return result;
}
int main(int argc, char **argv) {
  if (argc != 3 ||
      (strcmp(argv[1], "prepare") && strcmp(argv[1], "update") &&
       strcmp(argv[1], "read"))) {
    fprintf(stderr, "usage: %s prepare|update|read OWNED_STORE\n", argv[0]);
    return 2;
  }
  if (sha_selftest()) { fprintf(stderr, "local SHA-256 self-check failed\n"); return 1; }
  if (strcmp(BLOSC2_VERSION_STRING, "3.3.2") ||
      strcmp(blosc2_get_version_string(), "3.3.2")) {
    fprintf(stderr, "exact Blosc2 3.3.2 header/runtime required\n"); return 1;
  }
  blosc2_init();
  if (cix_blosc2_register() < 0) {
    fprintf(stderr, "CIX codec registration failed\n"); blosc2_destroy(); return 1;
  }
  const char *name = NULL;
  if (blosc2_compcode_to_compname(CIX_SCHUNK_CODEC_ID, &name) != CIX_SCHUNK_CODEC_ID ||
      !name || strcmp(name, "cix-native-v1")) {
    fprintf(stderr, "registered local codec identity differs\n");
    blosc2_destroy(); return 1;
  }
  int result;
  if (!strcmp(argv[1], "prepare")) result = prepare_store(argv[2]);
  else if (!strcmp(argv[1], "update")) result = update_store(argv[2]);
  else result = read_store(argv[2]);
  if (providers()) result = 1;
  if (fflush(stdout) != 0 || fflush(stderr) != 0) result = 1;
  blosc2_destroy();
  return result;
}
