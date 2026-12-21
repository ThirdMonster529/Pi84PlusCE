#ifndef PI84_LOOK_H
#define PI84_LOOK_H
#include "ui.h"
#define CUSTOM_COUNT 4
#define LOOK_NAMES 13
#define LOOK_COUNT (THEME_COUNT+CUSTOM_COUNT)
#define LOOK_SIZE 152
typedef struct {char name[LOOK_NAMES];uint8_t rgb[7][3];} custom_t;
typedef struct {uint8_t active,font,spacing,shape,full,scrollbar,animation;custom_t custom[CUSTOM_COUNT];} look_t;
extern const uint8_t look_indices[7];
const char *look_name(const look_t *look,uint8_t i);
void look_colors(const look_t *look,uint8_t i,uint8_t out[14][3]);
bool look_readable(const custom_t *c);
void look_defaults(look_t *look);
void look_load(look_t *look);
bool look_save(const look_t *look);
void look_encode(const look_t *look,uint8_t *b);
bool look_decode(look_t *out,const uint8_t *b,uint16_t n);
#endif
