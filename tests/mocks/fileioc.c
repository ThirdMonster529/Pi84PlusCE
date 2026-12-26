/* Host simulation for slot commit/select logic, not the real CE storage driver. */
#include "fileioc.h"
#include "tice.h"
#include <string.h>
#include <stdbool.h>
static struct {char name[10];uint8_t type;bool exists,archived;size_t size,pos;uint8_t data[60000];} vars[8];
static bool fail_archive,fail_resize;
static size_t free_ram=150000;
size_t os_MemChk(void **p){if(p)*p=NULL;return free_ram;}
void mock_free_ram(size_t n){free_ram=n;}
static int fail_archive_type=-1;
static int locate(const char *n,uint8_t type){for(int i=0;i<8;i++)if(vars[i].exists&&vars[i].type==type&&!strcmp(n,vars[i].name))return i;return -1;}
uint8_t ti_OpenVar(const char *n,const char *mode,uint8_t type){
    int i=locate(n,type);
    if(mode[0]=='w'){
        if(i<0)for(int j=0;j<8;j++)if(!vars[j].exists){i=j;break;}
        if(i<0)return 0;
        vars[i].exists=true;vars[i].archived=false;vars[i].type=type;vars[i].size=0;
        strcpy(vars[i].name,n);
    }else if(i<0)return 0;
    vars[i].pos=0;return i+1;
}
uint8_t ti_Open(const char *n,const char *m){return ti_OpenVar(n,m,OS_TYPE_APPVAR);}
int ti_Close(uint8_t h){return h!=0;}
size_t ti_Read(void *d,size_t n,size_t c,uint8_t h){if(!h)return 0;size_t bytes=n*c,i=h-1;if(bytes>vars[i].size-vars[i].pos)return 0;memcpy(d,vars[i].data+vars[i].pos,bytes);vars[i].pos+=bytes;return c;}
size_t ti_Write(const void *d,size_t n,size_t c,uint8_t h){if(!h)return 0;size_t bytes=n*c,i=h-1;if(bytes>sizeof vars[i].data-vars[i].pos)return 0;memcpy(vars[i].data+vars[i].pos,d,bytes);vars[i].pos+=bytes;if(vars[i].pos>vars[i].size)vars[i].size=vars[i].pos;return c;}
uint16_t ti_GetSize(uint8_t h){return h?vars[h-1].size:0;}
int ti_IsArchived(uint8_t h){return h&&vars[h-1].archived;}
int ti_SetArchiveStatus(uint8_t a,uint8_t h){if(!h||fail_archive||vars[h-1].type==fail_archive_type)return 0;vars[h-1].archived=a;return 1;}
int ti_DeleteVar(const char *n,uint8_t t){int i=locate(n,t);if(i<0)return 0;vars[i].exists=false;return 1;}
int ti_Delete(const char *n){return ti_DeleteVar(n,OS_TYPE_APPVAR);}
void mock_fail_archive(bool fail){fail_archive=fail;}

int ti_Resize(size_t size,uint8_t h){if(!h||size>60000||fail_resize)return 0;vars[h-1].size=size;return (int)size;}
int ti_Rewind(uint8_t h){if(h)vars[h-1].pos=0;return h!=0;}
void mock_reset(void){memset(vars,0,sizeof vars);fail_archive=false;fail_resize=false;fail_archive_type=-1;free_ram=150000;}

void mock_fail_resize(bool fail){fail_resize=fail;}
void mock_fail_archive_type(int type){fail_archive_type=type;}
