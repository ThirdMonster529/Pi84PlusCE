#include "slots.h"
#include <fileioc.h>
#include <tice.h>
#include <string.h>
const char *slot_program(uint8_t slot){return slot?"P84B":"P84A";}
const char *slot_metadata(uint8_t slot){return slot?"P84MB":"P84MA";}
uint32_t crc32_update(uint32_t crc,const uint8_t *data,size_t n){
    while(n--){
        crc^=*data++;
        for(uint8_t i=0;i<8;i++) crc=(crc>>1)^(0xEDB88320UL & (0UL-(crc&1)));
    }
    return crc;
}
static uint32_t read32(const uint8_t *b){return (uint32_t)b[0]|((uint32_t)b[1]<<8)|((uint32_t)b[2]<<16)|((uint32_t)b[3]<<24);}
static void write32(uint8_t *b,uint32_t v){for(uint8_t i=0;i<4;i++)b[i]=(uint8_t)(v>>(8*i));}
void slot_record_encode(uint8_t b[SLOT_RECORD_SIZE],const slot_record *r){
    memcpy(b,"P84M",4);write32(b+4,r->version);b[8]=(uint8_t)r->size;b[9]=(uint8_t)(r->size>>8);write32(b+10,r->crc);
}
bool slot_record_decode(const uint8_t b[SLOT_RECORD_SIZE],slot_record *r){
    if(memcmp(b,"P84M",4))return false;
    r->version=read32(b+4);r->size=(uint16_t)(b[8]|((uint16_t)b[9]<<8));r->crc=read32(b+10);
    return r->version>0&&r->version<=0xffffffUL&&r->size>=4&&r->size<=MAX_PROGRAM;
}
bool slot_read(uint8_t slot,slot_record *record){
    uint8_t b[SLOT_RECORD_SIZE];uint8_t f=ti_Open(slot_metadata(slot),"r");
    if(!f)return false;
    bool ok=ti_GetSize(f)==sizeof b&&ti_Read(b,1,sizeof b,f)==sizeof b;
    ti_Close(f);return ok&&slot_record_decode(b,record);
}
bool slot_check(uint8_t slot,const slot_record *r){
    uint8_t f=ti_OpenVar(slot_program(slot),"r",OS_TYPE_PROT_PRGM);
    if(!f)return false;
    uint8_t b[256];uint32_t crc=0xffffffffUL;uint16_t left=r->size;
    bool good=ti_GetSize(f)==left;
    bool first=true;
    while(good&&left){
        uint16_t take=left>sizeof b?sizeof b:left;
        if(ti_Read(b,1,take,f)!=take){good=false;break;}
        if(first&&(b[0]!=0xef||b[1]!=0x7b)){good=false;break;}
        first=false;crc=crc32_update(crc,b,take);left-=take;
    }
    ti_Close(f);
    return good&&(crc^0xffffffffUL)==r->crc;
}
bool slot_invalidate(uint8_t slot){
    uint8_t f=ti_Open(slot_metadata(slot),"r");
    if(!f)return true;
    ti_Close(f);ti_Delete(slot_metadata(slot));
    f=ti_Open(slot_metadata(slot),"r");
    if(f){ti_Close(f);return false;}
    return true;
}
bool slot_commit(uint8_t slot,const slot_record *r){
    // Called after USB + GraphX stop: archive garbage collection cannot stall the link.
    if(!slot_check(slot,r))return false;
    uint8_t f=ti_OpenVar(slot_program(slot),"r",OS_TYPE_PROT_PRGM);
    if(!f)return false;
    bool ok=ti_IsArchived(f)||ti_SetArchiveStatus(true,f);
    ti_Close(f);
    if(!ok||!slot_check(slot,r))return false;
    uint8_t b[SLOT_RECORD_SIZE];slot_record_encode(b,r);
    f=ti_Open(slot_metadata(slot),"w");
    if(!f)return false;
    ok=ti_Write(b,1,sizeof b,f)==sizeof b;
    if(ok)ok=ti_SetArchiveStatus(true,f);
    ti_Close(f);
    if(!ok){slot_invalidate(slot);return false;}
    slot_record actual;
    return slot_read(slot,&actual)&&actual.version==r->version&&actual.size==r->size&&actual.crc==r->crc;
}
