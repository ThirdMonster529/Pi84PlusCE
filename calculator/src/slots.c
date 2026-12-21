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
uint8_t slot_prepare(uint8_t slot,uint16_t size){
    // Caller has already checked version, slot and invalidated only the inactive marker.
    if(slot>1||size<4||size>MAX_PROGRAM)return 0;
    uint8_t f=ti_OpenVar(slot_program(slot),"w+",OS_TYPE_PROT_PRGM);
    if(!f)return 0;
    // Allocate once up front. Repeated allocation/compaction while receiving USB
    // traffic can otherwise take a long time and fail halfway through a transfer.
    if(ti_Resize(size,f)!=(int)size||ti_GetSize(f)!=size){
        ti_Close(f);ti_DeleteVar(slot_program(slot),OS_TYPE_PROT_PRGM);return 0;
    }
    ti_Rewind(f);
    return f;
}
static bool archived(const char *name,uint8_t type){
    uint8_t f=ti_OpenVar(name,"r",type);
    if(!f)return false;
    bool ok=ti_IsArchived(f)!=0;ti_Close(f);return ok;
}
uint8_t slot_commit_detail(uint8_t slot,const slot_record *r){
    // Called after USB + GraphX stop: archive garbage collection cannot stall the link.
    if(!slot_check(slot,r))return UP_READBACK_FAIL;
    uint8_t f=ti_OpenVar(slot_program(slot),"r",OS_TYPE_PROT_PRGM);
    if(!f)return UP_READBACK_FAIL;
    bool ok=ti_IsArchived(f)||ti_SetArchiveStatus(true,f);
    ti_Close(f);
    if(!ok||!archived(slot_program(slot),OS_TYPE_PROT_PRGM))return UP_ARCHIVE_FAIL;
    if(!slot_check(slot,r))return UP_READBACK_FAIL;
    uint8_t b[SLOT_RECORD_SIZE];slot_record_encode(b,r);
    f=ti_Open(slot_metadata(slot),"w");
    if(!f)return UP_META_FAIL;
    ok=ti_Write(b,1,sizeof b,f)==sizeof b;
    if(ok)ok=ti_SetArchiveStatus(true,f);
    ti_Close(f);
    if(!ok){slot_invalidate(slot);return UP_META_FAIL;}
    slot_record actual;
    if(!archived(slot_metadata(slot),OS_TYPE_APPVAR)||!slot_read(slot,&actual)||
       actual.version!=r->version||actual.size!=r->size||actual.crc!=r->crc){
        slot_invalidate(slot);return UP_META_VERIFY_FAIL;
    }
    return UP_COMMITTED;
}
bool slot_commit(uint8_t slot,const slot_record *r){return slot_commit_detail(slot,r)==UP_COMMITTED;}

// Small local receipt survives a normal USB reconnect/program restart. It is
// in RAM intentionally to avoid a second flash transaction/GC on every update.
// The validated archived slot marker, not this diagnostic receipt, is authoritative.
bool slot_receipt_write(uint8_t state,uint8_t slot,uint32_t version){
    uint8_t b[RECEIPT_SIZE];memcpy(b,"P84R",4);b[4]=state;b[5]=slot;write32(b+6,version);
    uint8_t f=ti_Open("P84UR","w");
    if(!f)return false;
    bool ok=ti_Write(b,1,sizeof b,f)==sizeof b;ti_Close(f);return ok;
}
bool slot_receipt_read(uint8_t *state,uint8_t *slot,uint32_t *version){
    uint8_t b[RECEIPT_SIZE];uint8_t f=ti_Open("P84UR","r");
    if(!f)return false;
    bool ok=ti_GetSize(f)==sizeof b&&ti_Read(b,1,sizeof b,f)==sizeof b;ti_Close(f);
    if(!ok||memcmp(b,"P84R",4)||b[4]>UP_LAUNCH_FAIL||b[4]==UP_NONE||b[5]>1)return false;
    uint32_t v=read32(b+6);if(!v||v>0xffffffUL)return false;
    *state=b[4];*slot=b[5];*version=v;return true;
}
