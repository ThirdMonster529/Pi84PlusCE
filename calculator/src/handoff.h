#ifndef PI84_HANDOFF_H
#define PI84_HANDOFF_H
#include <stdint.h>
#include <stdbool.h>
#define UPDATER_NAME "P84UPD"
bool updater_present(void);
bool updater_request(uint8_t slot,uint32_t version,bool manual);
bool updater_take(uint8_t *slot,uint32_t *version,bool *manual);
bool updater_skip_auto(void);
void updater_set_skip(void);
void updater_clear_request(void);
#endif
