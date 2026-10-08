/* Separate process consuming only the public installed C stream ABI. */
#include <cix_stream.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define LIMIT (1u << 20)
#define CAP 11
#define CALLS 200000
static void fail(const char *s) { fprintf(stderr,"FAIL %s\n",s); exit(1); }
static unsigned char *read_file(const char *path, size_t *size) {
 FILE *f=fopen(path,"rb"); if(!f) fail("open");
 if(fseek(f,0,SEEK_END)) fail("seek"); long n=ftell(f);
 if(n<0 || n>LIMIT || fseek(f,0,SEEK_SET)) fail("file bound");
 unsigned char *p=malloc((size_t)n+1); if(!p) fail("allocation");
 if(fread(p,1,(size_t)n,f)!=(size_t)n || fclose(f)) fail("read"); *size=(size_t)n; return p;
}
static const char *state_name(uint32_t s) {
 switch(s) { case CIX_STREAM_NEEDS_INPUT:return "NeedsInput"; case CIX_STREAM_NEEDS_OUTPUT:return "NeedsOutput"; case CIX_STREAM_FINISHED:return "Finished"; default:fail("unknown state"); } return "";
}
int main(int argc,char **argv) {
 if(argc!=4) fail("usage: decoder archive expected restored");
 size_t n,expected_n; unsigned char *in=read_file(argv[1],&n),*expected=read_file(argv[2],&expected_n);
 if(n<5 || memcmp(in,"CIXG1",5)) fail("magic");
 cix_options_v1 options; if(cix_options_v1_default(&options)!=CIX_STATUS_OK) fail("options");
 options.workers=1; options.output_limit=LIMIT; options.memory_limit=64u<<20;
 cix_stream_decoder *d=NULL; if(cix_stream_decoder_create(&options,&d)!=CIX_STATUS_OK || !d) fail("create");
 unsigned char *restored=malloc(LIMIT),out[CAP]; if(!restored) fail("allocation");
 size_t pos=0,total=0,calls=0,backpressure=0; uint32_t state=CIX_STREAM_NEEDS_INPUT;
 while(pos<n || state==CIX_STREAM_NEEDS_OUTPUT) {
  size_t offered=n-pos; if(offered>19) offered=19;
  cix_stream_result_v1 r={0};
  if(cix_stream_decoder_process(d,offered?in+pos:NULL,offered,out,CAP,&r)!=CIX_STATUS_OK) fail("process status");
  if(++calls>CALLS || r.consumed>offered || r.produced>CAP || total+r.produced>LIMIT) fail("progress bounds");
  printf("Process offered=%zu consumed=%zu produced=%zu state=%s\n",offered,r.consumed,r.produced,state_name(r.state));
  if(r.state==CIX_STREAM_NEEDS_OUTPUT) backpressure++;
  if(!r.consumed && !r.produced && (offered || r.state==CIX_STREAM_NEEDS_OUTPUT)) fail("stalled");
  pos+=r.consumed; memcpy(restored+total,out,r.produced); total+=r.produced; state=r.state;
  if(state==CIX_STREAM_FINISHED && pos!=n) fail("unconsumed trailing input");
 }
 do {
  cix_stream_result_v1 r={0};
  if(cix_stream_decoder_finish(d,out,CAP,&r)!=CIX_STATUS_OK) fail("finish status");
  if(++calls>CALLS || r.consumed || r.produced>CAP || total+r.produced>LIMIT) fail("finish bounds");
  printf("Finish consumed=%zu produced=%zu state=%s\n",r.consumed,r.produced,state_name(r.state));
  if(r.state!=CIX_STREAM_FINISHED && (r.state!=CIX_STREAM_NEEDS_OUTPUT || !r.produced)) fail("finish stalled");
  memcpy(restored+total,out,r.produced); total+=r.produced; state=r.state;
 } while(state!=CIX_STREAM_FINISHED);
 cix_stream_decoder_destroy(d);
 if(total!=expected_n || memcmp(restored,expected,total)) fail("byte comparison");
 FILE *f=fopen(argv[3],"wb"); if(!f || fwrite(restored,1,total,f)!=total || fclose(f)) fail("write");
 printf("C_PASS archive=%zu restored=%zu calls=%zu needs_output=%zu exact=yes\n",n,total,calls,backpressure);
 free(in);free(expected);free(restored);return 0;
}
