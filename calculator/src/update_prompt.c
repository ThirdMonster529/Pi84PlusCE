#include "update_prompt.h"
#include <fileioc.h>
#include <string.h>
#define DEFERRED "P84DEFR"
static uint32_t decode32(const uint8_t *b){
    return (uint32_t)b[0]|((uint32_t)b[1]<<8)|((uint32_t)b[2]<<16)|((uint32_t)b[3]<<24);
}
uint32_t update_offer_version(const uint8_t *data,uint16_t size){
    if(size!=9||memcmp(data,"OFFER",5))return 0;
    uint32_t v=decode32(data+5);
    return v<=0xffffffUL?v:0;
}
bool update_offer_wanted(uint32_t running,uint32_t offered,uint32_t deferred){
    return offered>running&&offered>deferred&&offered<=0xffffffUL;
}
/* Tiny shared record, independent of the A/B slots and chat data. A missing
 * or invalid record can at worst cause another optional prompt. */
uint32_t update_deferred_load(void){
    uint8_t b[8],f=ti_Open(DEFERRED,"r");
    if(!f)return 0;
    bool ok=ti_GetSize(f)==sizeof b&&ti_Read(b,1,sizeof b,f)==sizeof b;
    ti_Close(f);
    if(!ok||memcmp(b,"P84S",4)||b[7]!=(uint8_t)(b[4]^b[5]^b[6]^0xa5))return 0;
    return (uint32_t)b[4]|((uint32_t)b[5]<<8)|((uint32_t)b[6]<<16);
}
bool update_deferred_save(uint32_t v){
    if(!v||v>0xffffffUL)return false;
    uint32_t old=update_deferred_load();
    if(old>=v){
        uint8_t f=ti_Open(DEFERRED,"r");
        if(f){bool archived=ti_IsArchived(f)!=0;ti_Close(f);if(archived)return true;}
        v=old;
    }
    uint8_t b[8]={'P','8','4','S',(uint8_t)v,(uint8_t)(v>>8),(uint8_t)(v>>16),0};
    b[7]=(uint8_t)(b[4]^b[5]^b[6]^0xa5);
    uint8_t f=ti_Open(DEFERRED,"w");
    if(!f)return false;
    bool ok=ti_Write(b,1,sizeof b,f)==sizeof b;
    if(ok)ok=ti_SetArchiveStatus(true,f);
    ti_Close(f);
    return ok&&update_deferred_load()==v;
}
