// SPDX-License-Identifier: MIT
/*
 * Independent installed-host consumer for the CIX QuixDB Squash plugin.
 *
 * Usage: consumer MODE /absolute/plugin-root [/absolute/fixtures]
 *
 * plugin-root contains cix/squash.ini and
 * cix/libsquash0.8-plugin-cix.so.  This source intentionally exercises the
 * host's public codec, splice, and native stream APIs; it does not call the
 * legacy cix_squash_splice symbol directly.
 */
#include <squash.h>
#include <pthread.h>

#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define CONTRACT_CAPACITY (UINT64_C(2) * 1024 * 1024)
#define IO_CHUNK 4096U

struct Bytes {
  const uint8_t *input;
  size_t input_size;
  size_t input_pos;
  uint8_t *output;
  size_t output_capacity;
  size_t output_size;
  size_t read_slice;
};

static int fail(const char *message) {
  fprintf(stderr, "squash CIX contract: %s\n", message);
  return 0;
}

static void fill_random(uint8_t *data, size_t size) {
  uint32_t value = UINT32_C(0x9e3779b9);
  size_t index;
  for (index = 0; index < size; ++index) {
    value = value * UINT32_C(1664525) + UINT32_C(1013904223);
    data[index] = (uint8_t) (value >> 24);
  }
}

static SquashStatus read_fragment(size_t *size, uint8_t data[], void *opaque) {
  struct Bytes *bytes = (struct Bytes *) opaque;
  size_t available;
  size_t amount;
  if (size == NULL || data == NULL || bytes == NULL) return SQUASH_BAD_PARAM;
  available = bytes->input_size - bytes->input_pos;
  if (available == 0) {
    *size = 0;
    return SQUASH_END_OF_STREAM;
  }
  amount = *size < available ? *size : available;
  if (bytes->read_slice != 0 && amount > bytes->read_slice) amount = bytes->read_slice;
  memcpy(data, bytes->input + bytes->input_pos, amount);
  bytes->input_pos += amount;
  *size = amount;
  return SQUASH_OK;
}

static SquashStatus write_all(size_t *size, const uint8_t data[], void *opaque) {
  struct Bytes *bytes = (struct Bytes *) opaque;
  size_t available;
  if (size == NULL || data == NULL || bytes == NULL) return SQUASH_BAD_PARAM;
  available = bytes->output_capacity - bytes->output_size;
  if (*size > available) {
    *size = available;
    return SQUASH_BUFFER_FULL;
  }
  if (*size != 0) memcpy(bytes->output + bytes->output_size, data, *size);
  bytes->output_size += *size;
  return SQUASH_OK;
}

static int buffer_roundtrip(SquashCodec *codec, const uint8_t *input, size_t input_size) {
  uint8_t *archive = NULL;
  uint8_t *restored = NULL;
  size_t archive_capacity = input_size * 2 + 16384;
  size_t archive_size = archive_capacity;
  /* Squash's public buffer API rejects a zero-capacity destination even when
   * decoding an empty asset. Supply its required one-byte working buffer. */
  size_t restored_size = input_size == 0 ? 1 : input_size;
  SquashStatus status;
  int ok = 0;

  archive = (uint8_t *) malloc(archive_capacity);
  restored = (uint8_t *) malloc(input_size == 0 ? 1 : input_size);
  if (archive == NULL || restored == NULL) goto done;
  status = squash_codec_compress(codec, &archive_size, archive, input_size, input, (void *) 0);
  if (status != SQUASH_OK || archive_size == 0 || archive_size > archive_capacity) {
    fprintf(stderr, "compress input=%zu status=%d size=%zu\n", input_size, status, archive_size);
    goto done;
  }
  status = squash_codec_decompress(codec, &restored_size, restored, archive_size, archive, (void *) 0);
  if (status != SQUASH_OK || restored_size != input_size ||
      (input_size != 0 && memcmp(restored, input, input_size) != 0)) {
    fprintf(stderr, "decompress input=%zu archive=%zu status=%d restored=%zu\n",
        input_size, archive_size, status, restored_size);
    goto done;
  }
  ok = 1;
done:
  free(archive);
  free(restored);
  return ok;
}

static int buffer_failures(SquashCodec *codec, const uint8_t *input, size_t input_size) {
  uint8_t archive[65536];
  uint8_t restored[32768];
  uint8_t one = 0;
  size_t archive_size = sizeof(archive);
  size_t restored_size = input_size;
  size_t too_small = 0;
  size_t one_byte = 1;
  SquashStatus status;

  /* The plugin must report a zero-capacity destination as insufficient, before
   * CIX receives a caller buffer. */
  status = squash_codec_compress(codec, &too_small, &one, input_size, input, (void *) 0);
  if (status != SQUASH_BUFFER_FULL) return 0;
  status = squash_codec_compress(codec, &one_byte, &one, input_size, input, (void *) 0);
  if (status != SQUASH_BUFFER_FULL) return 0;

  status = squash_codec_compress(codec, &archive_size, archive, input_size, input, (void *) 0);
  if (status != SQUASH_OK || archive_size + 1 > sizeof(archive) || input_size > sizeof(restored)) return 0;
  archive[archive_size / 2] ^= UINT8_C(0x80);
  status = squash_codec_decompress(codec, &restored_size, restored, archive_size, archive, (void *) 0);
  if (status == SQUASH_OK) return 0;
  archive[archive_size / 2] ^= UINT8_C(0x80);

  archive[archive_size] = UINT8_C(0xa5);
  restored_size = input_size;
  status = squash_codec_decompress(codec, &restored_size, restored, archive_size + 1, archive, (void *) 0);
  return status != SQUASH_OK;
}

static int splice_roundtrip(SquashCodec *codec, const uint8_t *input, size_t input_size) {
  uint8_t *archive = NULL;
  uint8_t *restored = NULL;
  struct Bytes state;
  SquashStatus status;
  int ok = 0;

  archive = (uint8_t *) malloc(CONTRACT_CAPACITY);
  restored = (uint8_t *) malloc(input_size == 0 ? 1 : input_size);
  if (archive == NULL || restored == NULL) goto done;
  state = (struct Bytes) { input, input_size, 0, archive, CONTRACT_CAPACITY, 0, 13 };
  status = squash_splice_custom(codec, SQUASH_STREAM_COMPRESS, write_all,
      read_fragment, &state, 0, (void *) 0);
  if (status != SQUASH_OK || state.input_pos != input_size || state.output_size == 0) goto done;

  state = (struct Bytes) { archive, state.output_size, 0, restored, input_size, 0, 11 };
  status = squash_splice_custom(codec, SQUASH_STREAM_DECOMPRESS, write_all,
      read_fragment, &state, 0, (void *) 0);
  if (status != SQUASH_OK || state.input_pos != state.input_size ||
      state.output_size != input_size ||
      (input_size != 0 && memcmp(restored, input, input_size) != 0)) goto done;
  ok = 1;
done:
  free(archive);
  free(restored);
  return ok;
}

static int stream_write(uint8_t *destination, size_t capacity, size_t *used,
    const uint8_t *data, size_t size) {
  if (*used > capacity || size > capacity - *used ||
      (size != 0 && data == NULL)) return 0;
  if (size != 0) memcpy(destination + *used, data, size);
  *used += size;
  return 1;
}

static int stream_once(SquashCodec *codec, SquashStreamType type,
    const uint8_t *input, size_t input_size, uint8_t *output,
    size_t output_capacity, size_t *output_size) {
  SquashStream *stream = squash_stream_new(codec, type, (void *) 0);
  size_t input_pos = 0;
  SquashStatus status = SQUASH_OK;
  size_t calls = 0;
  if (stream == NULL) return 0;
  *output_size = 0;
  while (input_pos < input_size) {
    size_t offered = input_size - input_pos;
    if (offered > 17) offered = 17;
    stream->next_in = input + input_pos;
    stream->avail_in = offered;
    do {
      uint8_t buffer[IO_CHUNK];
      size_t made;
      stream->next_out = buffer;
      stream->avail_out = sizeof(buffer);
      if (++calls > 100000) { squash_object_unref(stream); return 0; }
      status = squash_stream_process(stream);
      made = sizeof(buffer) - stream->avail_out;
      if (status < 0 || !stream_write(output, output_capacity, output_size, buffer, made)) {
        fprintf(stderr, "stream process type=%d status=%d remaining=%zu\n", type, status, stream->avail_in);
        squash_object_unref(stream);
        return 0;
      }
      if (status == SQUASH_END_OF_STREAM) {
        int complete = stream->avail_in == 0 && input_pos + offered == input_size &&
            stream->state == SQUASH_STREAM_STATE_FINISHED &&
            stream->total_in == input_size && stream->total_out == *output_size;
        squash_object_unref(stream);
        return complete;
      }
    } while (stream->avail_in != 0 || status == SQUASH_PROCESSING);
    input_pos += offered;
  }
  do {
    uint8_t buffer[IO_CHUNK];
    size_t made;
    stream->next_out = buffer;
    stream->avail_out = sizeof(buffer);
    if (++calls > 100000) { squash_object_unref(stream); return 0; }
    status = squash_stream_finish(stream);
    made = sizeof(buffer) - stream->avail_out;
    if (status < 0 || !stream_write(output, output_capacity, output_size, buffer, made)) {
      fprintf(stderr, "stream finish type=%d status=%d\n", type, status);
      squash_object_unref(stream);
      return 0;
    }
  } while (status == SQUASH_PROCESSING);
  if (status != SQUASH_OK || stream->state != SQUASH_STREAM_STATE_FINISHED ||
      stream->total_in != input_size || stream->total_out != *output_size) {
    squash_object_unref(stream);
    return 0;
  }
  squash_object_unref(stream);
  return 1;
}

static int stream_roundtrip(SquashCodec *codec, const uint8_t *input, size_t input_size) {
  uint8_t *archive = (uint8_t *) malloc(CONTRACT_CAPACITY);
  uint8_t *restored = (uint8_t *) malloc(input_size == 0 ? 1 : input_size);
  size_t archive_size;
  size_t restored_size;
  int ok = archive != NULL && restored != NULL &&
      stream_once(codec, SQUASH_STREAM_COMPRESS, input, input_size, archive,
          CONTRACT_CAPACITY, &archive_size) &&
      stream_once(codec, SQUASH_STREAM_DECOMPRESS, archive, archive_size, restored,
          input_size, &restored_size) && restored_size == input_size &&
      (input_size == 0 || memcmp(restored, input, input_size) == 0);
  free(archive);
  free(restored);
  return ok;
}


/* These modes run in separate host processes. The decoder regenerates its
 * expected bytes, and receives only files written by the producer. */
#define ASSET_SIZE 65536U
#define ARCHIVE_CAPACITY 147456U
static void fixture(uint8_t *data, unsigned index) {
  if (index == 0) memset(data, 'I', ASSET_SIZE);
  else if (index == 1) fill_random(data, ASSET_SIZE);
  else { size_t i; for (i=0; i<ASSET_SIZE; ++i) data[i]=(uint8_t)(i%251); }
}
static int mappings(void) {
  FILE *f=fopen("/proc/self/maps", "r"); char line[8192];
  if (!f) return 0;
  puts("MAPPINGS_BEGIN");
  while (fgets(line,sizeof(line),f)) fputs(line,stdout);
  if (ferror(f)) { fclose(f); return 0; }
  fclose(f); puts("MAPPINGS_END"); return 1;
}
static int persisted(SquashCodec *codec, const char *directory, int decode) {
  uint8_t *plain=malloc(ASSET_SIZE), *archive=malloc(ARCHIVE_CAPACITY);
  uint8_t *restored=malloc(ASSET_SIZE); unsigned index; int ok=0;
  if (!plain || !archive || !restored) goto done;
  for (index=0; index<3; ++index) {
    char path[4096]; FILE *f; size_t archive_size=ARCHIVE_CAPACITY, restored_size=ASSET_SIZE;
    SquashStatus status;
    fixture(plain,index);
    if (snprintf(path,sizeof(path),"%s/asset-%u.cix",directory,index)<0 ||
        strlen(directory)+32>=sizeof(path)) goto done;
    if (!decode) {
      status=squash_codec_compress(codec,&archive_size,archive,ASSET_SIZE,plain,(void*)0);
      if (status!=SQUASH_OK || !archive_size || archive_size>ARCHIVE_CAPACITY) goto done;
      f=fopen(path,"wbx"); if (!f) goto done;
      if (fwrite(archive,1,archive_size,f)!=archive_size) { fclose(f); goto done; }
      if (fclose(f)) goto done;
    } else {
      f=fopen(path,"rb"); if (!f) goto done;
      archive_size=fread(archive,1,ARCHIVE_CAPACITY,f);
      if (!archive_size || ferror(f) || fgetc(f)!=EOF || ferror(f)) { fclose(f); goto done; }
      if (fclose(f)) goto done;
      status=squash_codec_decompress(codec,&restored_size,restored,archive_size,archive,(void*)0);
      if (status!=SQUASH_OK || restored_size!=ASSET_SIZE || memcmp(restored,plain,ASSET_SIZE)) goto done;
    }
    printf("PERSISTED_%s asset=%u input=%u archive=%zu\n",decode?"DECODE_PASS":"ENCODE_PASS",index,ASSET_SIZE,archive_size);
  }
  ok=1;
done: free(plain); free(archive); free(restored); return ok;
}
static int options_contract(SquashCodec *codec) {
  uint8_t plain[4096], archive[32768], restored[4096], default_archive[32768];
  size_t default_size=sizeof(default_archive); int level; SquashOptions *options;
  const SquashOptionInfo *info=squash_codec_get_option_info(codec);
  fill_random(plain,sizeof(plain));
  if (!info || !info[0].name || strcmp(info[0].name,"level") ||
      info[0].type!=SQUASH_OPTION_TYPE_RANGE_INT || info[0].info.range_int.min!=1 ||
      info[0].info.range_int.max!=9 || info[0].default_value.int_value!=6 || info[1].name) return 0;
  if (squash_options_get_int(NULL,codec,"level")!=6) return 0;
  if (squash_codec_compress(codec,&default_size,default_archive,sizeof(plain),plain,(void*)0)!=SQUASH_OK) return 0;
  options=squash_options_new(codec,(void*)0); if (!options) return 0;
  /* Keep a strong reference: host calls may sink floating options. */
  squash_object_ref_sink(options);
  if (squash_options_set_int(options,"level",0)==SQUASH_OK ||
      squash_options_set_int(options,"level",10)==SQUASH_OK ||
      squash_options_set_int(options,"unknown",6)==SQUASH_OK) { squash_object_unref(options); return 0; }
  for (level=1; level<=9; ++level) {
    size_t n=sizeof(archive), restored_size=sizeof(restored);
    if (squash_options_set_int(options,"level",level)!=SQUASH_OK ||
        squash_options_get_int(options,codec,"level")!=level ||
        squash_codec_compress_with_options(codec,&n,archive,sizeof(plain),plain,options)!=SQUASH_OK ||
        squash_codec_decompress_with_options(codec,&restored_size,restored,n,archive,options)!=SQUASH_OK ||
        restored_size!=sizeof(plain) || memcmp(restored,plain,sizeof(plain))) { squash_object_unref(options); return 0; }
    if (level==6 && (n!=default_size || memcmp(archive,default_archive,n))) { squash_object_unref(options); return 0; }
    printf("OPTIONS_PASS level=%d default=6\n",level);
  }
  squash_object_unref(options); return 1;
}
static int native_flags(SquashCodec *codec) {
  SquashCodecInfo info=squash_codec_get_info(codec); SquashStream *stream; SquashStatus status;
  uint8_t out[4096];
  if (!(info&SQUASH_CODEC_INFO_NATIVE_STREAMING) || (info&SQUASH_CODEC_INFO_CAN_FLUSH)) return 0;
  stream=squash_stream_new(codec,SQUASH_STREAM_COMPRESS,(void*)0); if (!stream) return 0;
  stream->next_out=out; stream->avail_out=sizeof(out); status=squash_stream_flush(stream);
  squash_object_unref(stream);
  if (status!=SQUASH_INVALID_OPERATION) return 0;
  puts("NATIVE_STREAMING_AND_FLUSH_REFUSAL_PASS"); return 1;
}
struct Worker { SquashCodec *codec; unsigned id; int ok; };
static void *independent_worker(void *opaque) {
  struct Worker *w=opaque; uint8_t input[4096]; fill_random(input,sizeof(input)); input[0]=(uint8_t)w->id;
  w->ok=buffer_roundtrip(w->codec,input,sizeof(input)) && stream_roundtrip(w->codec,input,sizeof(input));
  return NULL;
}
static int isolation(SquashCodec *codec) {
  struct Worker workers[2]={{codec,1,0},{codec,2,0}}; pthread_t threads[2];
  if (pthread_create(&threads[0],NULL,independent_worker,&workers[0])) return 0;
  if (pthread_create(&threads[1],NULL,independent_worker,&workers[1])) { pthread_join(threads[0],NULL); return 0; }
  if (pthread_join(threads[0],NULL) || pthread_join(threads[1],NULL)) return 0;
  if (!workers[0].ok || !workers[1].ok) return 0;
  puts("TWO_INDEPENDENT_STREAM_CONTEXTS_PASS"); return 1;
}
static int negative_decode(SquashCodec *codec, const uint8_t *plain, size_t n) {
  uint8_t archive[65536], restored[8192]; size_t compressed=sizeof(archive), size=n-1;
  if (!n || n>sizeof(restored) || squash_codec_compress(codec,&compressed,archive,n,plain,(void*)0)!=SQUASH_OK) return 0;
  if (squash_codec_decompress(codec,&size,restored,compressed,archive,(void*)0)!=SQUASH_BUFFER_FULL) return 0;
  size=n;
  if (squash_codec_decompress(codec,&size,restored,compressed/2,archive,(void*)0)==SQUASH_OK) return 0;
  archive[0]^=0x80; size=n;
  if (squash_codec_decompress(codec,&size,restored,compressed,archive,(void*)0)==SQUASH_OK) return 0;
  puts("SHORT_CAPACITY_TRUNCATED_BAD_MAGIC_PASS"); return 1;
}
static int checks(SquashCodec *codec) {
  uint8_t empty=0, one=0x42, random[4096], repeated[8192];
  fill_random(random,sizeof(random)); memset(repeated,'I',sizeof(repeated));
  if (!buffer_roundtrip(codec,&empty,0) || !buffer_roundtrip(codec,&one,1) ||
      !buffer_roundtrip(codec,random,sizeof(random)) || !buffer_roundtrip(codec,repeated,sizeof(repeated))) return fail("public buffer round trips");
  puts("EMPTY_ONE_RANDOM_REPEATED_BUFFER_PASS");
  if (!buffer_failures(codec,random,sizeof(random)) || !negative_decode(codec,random,sizeof(random))) return fail("negative buffer contract");
  if (!options_contract(codec) || !native_flags(codec)) return fail("options/native flags");
  if (!stream_roundtrip(codec,repeated,sizeof(repeated)) || !stream_roundtrip(codec,random,sizeof(random))) return fail("public fragmented native streams");
  puts("NATIVE_PROCESS_FINISH_FRAGMENTED_PASS");
  if (!splice_roundtrip(codec,repeated,sizeof(repeated)) || !splice_roundtrip(codec,random,sizeof(random))) return fail("public host splice");
  puts("PUBLIC_HOST_SPLICE_NATIVE_ROUTE_PASS");
  return isolation(codec);
}
int main(int argc, char **argv) {
  SquashCodec *codec; int ok=0;
  if (argc<3 || argv[2][0]!='/') { fprintf(stderr,"usage: %s MODE /absolute/plugin-root [/absolute/fixtures]\n",argv[0]); return 2; }
  if (squash_version()!=SQUASH_VERSION_CURRENT || strcmp(squash_version_api(),"0.8")) return 1;
  squash_set_default_search_path(argv[2]); codec=squash_get_codec("cix");
  if (!strcmp(argv[1],"missing")) {
    ok=codec==NULL || squash_codec_init(codec)!=SQUASH_OK;
    if (ok) puts("MISSING_PLUGIN_OR_LIBRARY_REFUSAL_PASS");
    return ok && mappings() ? 0 : 1;
  }
  if (!codec || squash_codec_init(codec)!=SQUASH_OK ||
      strcmp(squash_plugin_get_name(squash_codec_get_plugin(codec)),"cix")) return 1;
  printf("HOST_DISCOVERY_INIT_PASS version=%d api=%s plugin=cix\n",squash_version(),squash_version_api());
  if (!strcmp(argv[1],"check") && argc==3) ok=checks(codec);
  else if ((!strcmp(argv[1],"produce") || !strcmp(argv[1],"consume")) && argc==4 && argv[3][0]=='/')
    ok=persisted(codec,argv[3],!strcmp(argv[1],"consume"));
  return ok && mappings() ? 0 : 1;
}
