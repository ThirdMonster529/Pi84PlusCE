#ifndef PI84_RECEIVER_H
#define PI84_RECEIVER_H
#include "../../src/slots.h"
typedef enum { RX_OK,RX_BAD_HEADER,RX_ALREADY,RX_NO_RAM,RX_PREPARE,RX_BAD_CHUNK,RX_BAD_CRC,RX_READBACK,RX_UNAUTHORIZED } rx_result;
typedef struct {
    uint8_t source,handle; uint32_t version,crc; uint16_t received;
    slot_record offer; bool created,verified;
} receiver;
void rx_init(receiver *r,uint8_t source,uint32_t version);
rx_result rx_begin(receiver *r,const uint8_t *data,uint16_t size);
rx_result rx_begin_single(receiver *r,const uint8_t *data,uint16_t size,uint32_t requested);
rx_result rx_chunk(receiver *r,const uint8_t *data,uint16_t size);
rx_result rx_verify(receiver *r);
uint8_t rx_commit(receiver *r);
void rx_abort(receiver *r);
const char *rx_message(rx_result result);
#endif
