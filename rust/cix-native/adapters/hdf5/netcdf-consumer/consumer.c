/* SPDX-License-Identifier: MIT */
#include <netcdf.h>
#include <netcdf_filter.h>
#include <hdf5.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define N 4096
#define CHUNK 1024
static const unsigned parameters[5]={1,2,1,8,64};
static unsigned expected(size_t i) { return (unsigned)(i/CHUNK)*17U+3U; }
static void check(int rc) { if(rc!=NC_NOERR){fprintf(stderr,"netCDF error: %s\n",nc_strerror(rc));exit(1);} }
static void maps(void) { FILE *f=fopen("/proc/self/maps","r");char s[4096];if(!f)exit(1);while(fgets(s,sizeof s,f))if(strchr(s,'/'))fputs(s,stderr);fclose(f); }
int main(int argc,char **argv) {
 int nc,v,d,rc;unsigned data[N];size_t chunks[1]={CHUNK};
 if(argc!=3)return 2;
 if(!strcmp(argv[1],"write")) {
  check(nc_create(argv[2],NC_NETCDF4|NC_CLOBBER,&nc));check(nc_def_dim(nc,"sample",N,&d));
  check(nc_def_var(nc,"values",NC_UINT,1,&d,&v));check(nc_def_var_chunking(nc,v,NC_CHUNKED,chunks));
  check(nc_def_var_filter(nc,v,65001,5,parameters));check(nc_enddef(nc));
  for(size_t i=0;i<N;i++)data[i]=expected(i);
  check(nc_put_var_uint(nc,v,data));check(nc_close(nc));maps();puts("WRITE_CLOSED");return 0;
 }
 int negative=!strcmp(argv[1],"negative");
 if(!negative && strcmp(argv[1],"read"))return 2;
 if(negative) { unsigned mask=99; if(H5PLset_loading_state(0)<0 || H5PLget_loading_state(&mask)<0 || mask!=0)return 1;puts("DISCOVERY_MASK=0"); }
 check(nc_open(argv[2],NC_NOWRITE,&nc));check(nc_inq_varid(nc,"values",&v));
 size_t count=0;check(nc_inq_var_filter_ids(nc,v,&count,NULL));if(count!=1)return 1;
 unsigned id=0;check(nc_inq_var_filter_ids(nc,v,&count,&id));if(id!=65001)return 1;
 count=0;check(nc_inq_var_filter_info(nc,v,id,&count,NULL));if(count!=5)return 1;
 unsigned p[5];check(nc_inq_var_filter_info(nc,v,id,&count,p));if(memcmp(p,parameters,sizeof p))return 1;
 int storage;check(nc_inq_var_chunking(nc,v,&storage,chunks));if(storage!=NC_CHUNKED||chunks[0]!=CHUNK)return 1;
 nc_type type;int ndims;check(nc_inq_var(nc,v,NULL,&type,&ndims,&d,NULL));size_t extent;check(nc_inq_dimlen(nc,d,&extent));if(type!=NC_UINT||ndims!=1||extent!=N)return 1;
 puts("METADATA_FILTER=65001 PARAMS=1,2,1,8,64 EXTENT=4096 CHUNK=1024");
 memset(data,0xa5,sizeof data);rc=nc_get_var_uint(nc,v,data);
 if(negative) { maps();check(nc_close(nc));if(rc==NC_NOERR){fputs("unexpected restored output\n",stderr);return 1;}printf("EXPECTED_FILTERED_READ_FAILURE=%d\n",rc);return 0; }
 check(rc);for(size_t i=0;i<N;i++)if(data[i]!=expected(i))return 1;
 /* Reopen before each independent slice to avoid the full-read chunk cache. */
 check(nc_close(nc));
 const size_t starts[]={0,1024,2048,3072,1008};const size_t lengths[]={1024,1024,1024,1024,32};
 for(size_t s=0;s<5;s++){check(nc_open(argv[2],NC_NOWRITE,&nc));check(nc_inq_varid(nc,"values",&v));check(nc_get_vara_uint(nc,v,&starts[s],&lengths[s],data));for(size_t i=0;i<lengths[s];i++)if(data[i]!=expected(starts[s]+i))return 1;check(nc_close(nc));}
 maps();puts("EXACT_FULL_AND_FIVE_INDEPENDENT_SLICES_PASS");return 0;
}
