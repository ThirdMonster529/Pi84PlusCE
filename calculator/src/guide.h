#ifndef PI84_GUIDE_H
#define PI84_GUIDE_H
#include "text.h"
#define DOCUMENT_WIDTH 288
#define DOCUMENT_LINES 12
uint8_t guide_count(void);
const char *guide_title(uint8_t topic);
const char *guide_body(uint8_t topic);
uint16_t document_lines(const char *body, width_fn width);
uint16_t document_max_scroll(const char *body, width_fn width);
uint16_t document_move(uint16_t scroll, int direction, uint16_t max);
#endif
