#ifndef PI84_MUSIC_ART_H
#define PI84_MUSIC_ART_H
#include <stdint.h>

/* Retain the 64x64 image using 6 bits/pixel (64 colors) in 3072 bytes.
 * Incoming pixels are the existing 216-color cube, indices 16..231.
 * Each group of four pixels occupies three bytes; scanlines are independent.
 */
#define MUSIC_ART_SIDE 64
#define MUSIC_ART_PIXELS (MUSIC_ART_SIDE*MUSIC_ART_SIDE)
#define MUSIC_ART_PACKED (MUSIC_ART_PIXELS*3/4)

static inline uint8_t music_art_color(uint8_t pixel){
    uint8_t v=pixel-16;
    uint8_t r=(v/36*3+2)/5,g=(v/6%6*3+2)/5,b=(v%6*3+2)/5;
    return (r<<4)|(g<<2)|b;
}
static inline void music_art_put(uint8_t *art,uint16_t offset,uint8_t pixel){
    uint8_t code=music_art_color(pixel);
    uint8_t *p=art+(offset/4)*3;
    switch(offset%4){
        case 0:p[0]=code;break;
        case 1:p[0]|=code<<6;p[1]=code>>2;break;
        case 2:p[1]|=code<<4;p[2]=code>>4;break;
        case 3:p[2]|=code<<2;break;
    }
}
static inline uint8_t music_art_get(const uint8_t *art,uint16_t offset){
    const uint8_t *p=art+(offset/4)*3;
    uint8_t code;
    switch(offset%4){
        case 0:code=p[0]&63;break;
        case 1:code=(p[0]>>6)|(p[1]&15)<<2;break;
        case 2:code=(p[1]>>4)|(p[2]&3)<<4;break;
        default:code=p[2]>>2;break;
    }
    uint8_t r=((code>>4)*5+1)/3,g=(((code>>2)&3)*5+1)/3,b=((code&3)*5+1)/3;
    return 16+36*r+6*g+b;
}
#endif
