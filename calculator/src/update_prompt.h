#ifndef PI84_UPDATE_PROMPT_H
#define PI84_UPDATE_PROMPT_H
#include <stdbool.h>
#include <stdint.h>
/* A versioned metadata-only offer; version 0 means absent/invalid. */
uint32_t update_offer_version(const uint8_t *data,uint16_t size);
bool update_offer_wanted(uint32_t running,uint32_t offered,uint32_t deferred);
uint32_t update_deferred_load(void);
bool update_deferred_save(uint32_t version);
#endif
