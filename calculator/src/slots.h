#ifndef PI84_SLOTS_H
#define PI84_SLOTS_H
#include <stdint.h>
#include <stddef.h>
#include <stdbool.h>
#define MAX_PROGRAM 60000
#define LEGACY_MAX_PROGRAM 48000
#define SLOT_RECORD_SIZE 14
#define RECEIPT_SIZE 10
/* Receipt codes: no receipt, committing, committed, then precise failure. */
enum {UP_NONE, UP_COMMITTING, UP_COMMITTED, UP_READBACK_FAIL, UP_ARCHIVE_FAIL, UP_META_FAIL, UP_META_VERIFY_FAIL, UP_LAUNCH_FAIL};
typedef struct {uint32_t version;uint16_t size;uint32_t crc;} slot_record;
const char *slot_program(uint8_t slot);
const char *slot_metadata(uint8_t slot);
uint32_t crc32_update(uint32_t crc,const uint8_t *data,size_t n);
void slot_record_encode(uint8_t bytes[SLOT_RECORD_SIZE],const slot_record *r);
bool slot_record_decode(const uint8_t bytes[SLOT_RECORD_SIZE],slot_record *r);
bool slot_read(uint8_t slot,slot_record *record);
bool slot_check(uint8_t slot,const slot_record *record);
bool slot_invalidate(uint8_t slot);
uint8_t slot_prepare(uint8_t slot, uint16_t size);
uint8_t slot_commit_detail(uint8_t slot,const slot_record *record);
bool slot_commit(uint8_t slot,const slot_record *record);
bool slot_receipt_write(uint8_t state,uint8_t slot,uint32_t version);
bool slot_receipt_read(uint8_t *state,uint8_t *slot,uint32_t *version);
#endif
