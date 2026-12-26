/* Receiver storage state machine. Only the inactive program is ever writable. */
#include "receiver.h"
#include <tice.h>
#include <fileioc.h>
#include <string.h>
static uint32_t r32(const uint8_t *b){return (uint32_t)b[0]|((uint32_t)b[1]<<8)|((uint32_t)b[2]<<16)|((uint32_t)b[3]<<24);}
static uint16_t r16(const uint8_t *b){return (uint16_t)(b[0]|((uint16_t)b[1]<<8));}
void rx_init(receiver *r,uint8_t source,uint32_t version){memset(r,0,sizeof *r);r->source=source;r->version=version;r->crc=0xffffffffUL;}
rx_result rx_begin(receiver *r,const uint8_t *data,uint16_t n){
    if(n!=11||r->source>1||r->created||r->verified||data[0]!=(1-r->source))return RX_BAD_HEADER;
    slot_record o={r32(data+1),r16(data+5),r32(data+7)};
    if(o.version<=r->version||o.version>0xffffffUL||o.size<4||o.size>LEGACY_MAX_PROGRAM)return RX_BAD_HEADER;
    r->offer=o;
    uint8_t target=1-r->source;slot_record prior;
    if(slot_read(target,&prior)&&prior.version>=o.version&&slot_check(target,&prior)){
        if(prior.version==o.version&&(prior.size!=o.size||prior.crc!=o.crc))return RX_BAD_HEADER;
        r->offer=prior;return RX_ALREADY;
    }
    // Check while both prior slots are intact. Leave a small OS/VAT margin.
    void *free_ptr=NULL;
    if(os_MemChk(&free_ptr)<(size_t)o.size+512)return RX_NO_RAM;
    if(!slot_invalidate(target))return RX_PREPARE;
    r->handle=slot_prepare(target,o.size);
    if(!r->handle)return RX_PREPARE;
    r->created=true;r->received=0;r->crc=0xffffffffUL;return RX_OK;
}
/* Source 2 is the explicit single-program protocol; old A/B callers retain
 * their original behaviour and size ceiling.  A requested version is a
 * user-confirmed exact restore, including reinstall/downgrade. */
static uint8_t target_slot(const receiver *r){return r->source==2?0:1-r->source;}
rx_result rx_begin_single(receiver *r,const uint8_t *data,uint16_t n,uint32_t requested){
    if(n!=11||r->source!=2||r->created||r->verified||data[0]!=0)return RX_BAD_HEADER;
    slot_record o={r32(data+1),r16(data+5),r32(data+7)};
    if(!o.version||o.version>0xffffffUL||o.size<4||o.size>MAX_PROGRAM||
       (requested?o.version!=requested:o.version<=r->version))return RX_BAD_HEADER;
    /* Check before invalidating the only local program.  The Pi already has
       the trusted recovery payload; no live program is running here. */
    void *free_ptr=NULL;
    if(os_MemChk(&free_ptr)<(size_t)o.size+2048)return RX_NO_RAM;
    r->offer=o;
    if(!slot_invalidate(0))return RX_PREPARE;
    r->handle=slot_prepare(0,o.size);
    if(!r->handle)return RX_PREPARE;
    r->created=true;r->received=0;r->crc=0xffffffffUL;return RX_OK;
}
rx_result rx_chunk(receiver *r,const uint8_t *data,uint16_t n){
    if(n<3||!r->handle||r->verified)return RX_BAD_CHUNK;
    uint16_t offset=r16(data),amount=n-2;
    if(offset!=r->received||amount>r->offer.size-r->received||(!offset&&(amount<2||data[2]!=0xef||data[3]!=0x7b)))return RX_BAD_CHUNK;
    if(ti_Write(data+2,1,amount,r->handle)!=amount)return RX_BAD_CHUNK;
    r->crc=crc32_update(r->crc,data+2,amount);r->received+=amount;return RX_OK;
}
rx_result rx_verify(receiver *r){
    if(!r->handle||r->received!=r->offer.size||(r->crc^0xffffffffUL)!=r->offer.crc)return RX_BAD_CRC;
    ti_Close(r->handle);r->handle=0;
    if(!slot_check(target_slot(r),&r->offer))return RX_READBACK;
    r->verified=true;return RX_OK;
}
uint8_t rx_commit(receiver *r){
    if(!r->created||!r->verified||r->handle)return UP_READBACK_FAIL;
    uint8_t target=target_slot(r);
    slot_receipt_write(UP_COMMITTING,target,r->offer.version);
    uint8_t result=slot_commit_detail(target,&r->offer);
    slot_receipt_write(result,target,r->offer.version);
    // A later abort must never delete a committed slot, even on launch failure.
    r->created=false;r->verified=false;return result;
}
void rx_abort(receiver *r){
    if(r->handle){ti_Close(r->handle);r->handle=0;}
    if(r->created)ti_DeleteVar(slot_program(target_slot(r)),OS_TYPE_PROT_PRGM);
    r->created=false;r->verified=false;
}
const char *rx_message(rx_result result){
    switch(result){
        case RX_BAD_HEADER:return "Invalid target slot, version or size.";
        case RX_NO_RAM:return "Not enough RAM in updater. Backup unchanged.";
        case RX_PREPARE:return "Could not allocate inactive slot.";
        case RX_BAD_CHUNK:return "Program data or offset invalid.";
        case RX_BAD_CRC:return "Program length or checksum mismatch.";
        case RX_READBACK:return "Program readback failed.";
        default:return "Update not authorized.";
    }
}
