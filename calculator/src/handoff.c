/* One-shot RAM-only handoff; never overwrites or identifies an executable by
 * a remote name. The source slot is fixed by the running application's build. */
#include "handoff.h"
#include "slots.h"
#include <fileioc.h>
#include <tice.h>
#include <string.h>
#define REQUEST "P84UQ"
#define SKIP "P84US"
static bool program_exists(const char *name){
    uint8_t h=ti_OpenVar(name,"r",OS_TYPE_PROT_PRGM),b[2];
    if(!h)return false;
    bool ok=ti_GetSize(h)>=4&&ti_Read(b,1,2,h)==2&&b[0]==0xef&&b[1]==0x7b;
    ti_Close(h);return ok;
}
bool updater_present(void){return program_exists(UPDATER_NAME);}
void updater_clear_request(void){ti_Delete(REQUEST);}
bool updater_request(uint8_t slot,uint32_t version,bool manual){
    if(slot>1||!version||version>0xffffffUL||!updater_present())return false;
    uint8_t b[10]={'P','8','4','Q',slot,manual?1:0};
    for(uint8_t i=0;i<4;i++)b[6+i]=(uint8_t)(version>>(8*i));
    uint8_t h=ti_Open(REQUEST,"w");if(!h)return false;
    bool ok=ti_Write(b,1,sizeof b,h)==sizeof b;ti_Close(h);
    if(!ok)updater_clear_request();
    return ok;
}
bool updater_take(uint8_t *slot,uint32_t *version,bool *manual){
    uint8_t b[10];uint8_t h=ti_Open(REQUEST,"r");if(!h)return false;
    bool ok=ti_GetSize(h)==sizeof b&&ti_Read(b,1,sizeof b,h)==sizeof b;
    ti_Close(h);updater_clear_request();
    if(!ok||memcmp(b,"P84Q",4)||b[4]>1||b[5]>1||b[9]||!program_exists(slot_program(b[4])))return false;
    uint32_t v=(uint32_t)b[6]|((uint32_t)b[7]<<8)|((uint32_t)b[8]<<16);
    if(!v)return false;
    *slot=b[4];*version=v;*manual=b[5]!=0;return true;
}
void updater_set_skip(void){uint8_t h=ti_Open(SKIP,"w");if(h){const uint8_t b=0xa5;ti_Write(&b,1,1,h);ti_Close(h);}}
bool updater_skip_auto(void){uint8_t b=0,h=ti_Open(SKIP,"r");if(!h)return false;bool ok=ti_GetSize(h)==1&&ti_Read(&b,1,1,h)==1&&b==0xa5;ti_Close(h);ti_Delete(SKIP);return ok;}
