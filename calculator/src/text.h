#ifndef PI84_TEXT_H
#define PI84_TEXT_H
#include <stdint.h>
#include <stddef.h>
typedef uint16_t (*width_fn)(char c);
typedef struct { uint16_t start, end, next, width; } line_t;
// Return one display line, excluding whitespace at a wrap boundary.
line_t text_line(const char *text, uint16_t len, uint16_t start, uint16_t max_width, width_fn width);
#endif
