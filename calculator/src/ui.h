#ifndef PI84_UI_H
#define PI84_UI_H
#include <stdbool.h>
#include <stdint.h>

#define UI_COLORS 13
#define THEME_COUNT 12
extern const char *const theme_names[THEME_COUNT];
extern const uint8_t theme_rgb[THEME_COUNT][UI_COLORS][3];

typedef struct {uint16_t offset, length;} scrollbar_t;
// View-relative thumb. An empty/short page fills the track.
scrollbar_t scrollbar_geometry(uint16_t track,uint32_t total,uint32_t visible,uint32_t position);
uint8_t theme_load(void);
bool theme_save(uint8_t index);
typedef struct {uint8_t scale,spacing;} display_t;
display_t display_load(void);
bool display_save(display_t value);
uint8_t display_gap(display_t value);
uint8_t display_line_height(display_t value);
#endif
