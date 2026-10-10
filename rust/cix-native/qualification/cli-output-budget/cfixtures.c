#include "cix_stream.h"
#include <stdio.h>
int main(int argc,char **argv){
 if(argc!=3)return 1;
 cix_options_v1 o;if(cix_options_v1_default(&o)!=CIX_STATUS_OK)return 2;
 o.profile=CIX_PROFILE_FAST;o.workers=1;o.memory_limit=67108864;o.output_limit=1048576;
 cix_stream_encoder *e=NULL;if(cix_stream_encoder_create(&o,&e)!=CIX_STATUS_OK)return 3;
 FILE *in=fopen(argv[1],"rb"),*out=fopen(argv[2],"wb");if(!in||!out)return 4;
 unsigned char input[4096],output[4096];size_t n;int ok=1,done=0;
 while(ok && (n=fread(input,1,sizeof input,in))){size_t at=0;
 while(at<n){cix_stream_result_v1 r={0};if(cix_stream_encoder_process(e,input+at,n-at,output,sizeof output,&r)!=CIX_STATUS_OK){ok=0;break;}
 if(fwrite(output,1,r.produced,out)!=r.produced || (!r.consumed&&!r.produced)){ok=0;break;}at+=r.consumed;}}
 if(ferror(in))ok=0;
 for(int i=0;ok && i<1024;i++){cix_stream_result_v1 r={0};if(cix_stream_encoder_finish(e,output,sizeof output,&r)!=CIX_STATUS_OK){ok=0;break;}
 if(fwrite(output,1,r.produced,out)!=r.produced){ok=0;break;}if(r.state==CIX_STREAM_FINISHED){done=1;break;}}
 fclose(in);if(fclose(out))ok=0;cix_stream_encoder_destroy(e);
 FILE *m=fopen("/proc/self/maps","r");if(!m)return 5;char line[4096];while(fgets(line,sizeof line,m))fputs(line,stderr);fclose(m);
 return ok&&done?0:6;
}
