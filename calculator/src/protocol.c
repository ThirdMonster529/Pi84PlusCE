#include "protocol.h"
#include <string.h>
static const uint8_t magic[4] = {'P','8','4',1};
static uint16_t read16(const uint8_t *p) { return (uint16_t)(p[0] | ((uint16_t)p[1]<<8)); }
static void put16(uint8_t *p, uint16_t n) { p[0]=(uint8_t)n; p[1]=(uint8_t)(n>>8); }
static uint16_t crc16(const uint8_t *p, uint16_t n) {
    uint16_t crc=0xffff;
    while(n--) {
        // Equivalent CCITT-FALSE byte update, no eight-round bit loop/table.
        uint8_t x=(uint8_t)(crc>>8)^*p++;
        x^=x>>4;
        crc=(uint16_t)((crc<<8)^((uint16_t)x<<12)^((uint16_t)x<<5)^x);
    }
    return crc;
}
uint16_t packet_encode(uint8_t *out, uint8_t kind, uint16_t id, const void *data, uint16_t n) {
    if(n>P_MAX) return 0;
    memcpy(out,magic,4); out[4]=kind; put16(out+5,id); put16(out+7,n);
    if(n) memcpy(out+9,data,n);
    put16(out+9+n,crc16(out+4,n+5)); return n+P_OVERHEAD;
}
static void drop(parser_t *p,uint16_t count) {
    p->used-=count; memmove(p->buf,p->buf+count,p->used);
}
void parser_feed(parser_t *p, const uint8_t *bytes, size_t n, packet_cb cb) {
    // Fill the header then the bounded payload in chunks; retain partial frames.
    // On bad CRC/length, advance one byte and resynchronize as before.
    for(;;) {
        uint16_t need;
        if(p->used>=4 && memcmp(p->buf,magic,4)) {drop(p,1);continue;}
        if(p->used<9) need=9;
        else {
            uint16_t len=read16(p->buf+7);
            if(len>P_MAX) {drop(p,1);continue;}
            need=len+P_OVERHEAD;
            if(p->used>=need) {
                if(read16(p->buf+9+len)!=crc16(p->buf+4,len+5)){drop(p,1);continue;}
                cb(p->buf[4],read16(p->buf+5),p->buf+9,len);
                drop(p,need);continue;
            }
        }
        if(!n)return;
        uint16_t take=need-p->used;
        if(n<take)take=(uint16_t)n;
        memcpy(p->buf+p->used,bytes,take);
        p->used+=take;bytes+=take;n-=take;
    }
}
