/* Host simulation for slot commit/select logic, not the real CE storage driver. */
#include "fileioc.h"
#include "tice.h"
#include <string.h>
#include <stdbool.h>
static struct {char name[10];uint8_t type;bool exists,archived;size_t size,pos;uint8_t data[48000];} vars[6];
static bool fail_archive;
static int locate(const char *n,uint8_t type){for(int i=0;i<6;i++)if(vars[i].exists&&vars[i].type==type&&!strcmp(n,vars[i].name))return i;return -1;}
uint8_t ti_OpenVar(const char *n,const char *mode,uint8_t type){
    int i=locate(n,type);
    if(mode[0]=='w'){
        if(i<0)for(int j=0;j<6;j++)if(!vars[j].exists){i=j;break;}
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
int ti_SetArchiveStatus(uint8_t a,uint8_t h){if(!h||fail_archive)return 0;vars[h-1].archived=a;return 1;}
int ti_DeleteVar(const char *n,uint8_t t){int i=locate(n,t);if(i<0)return 0;vars[i].exists=false;return 1;}
int ti_Delete(const char *n){return ti_DeleteVar(n,OS_TYPE_APPVAR);}
void mock_fail_archive(bool fail){fail_archive=fail;}
