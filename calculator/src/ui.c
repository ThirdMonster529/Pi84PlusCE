#include "ui.h"
#include <fileioc.h>
#include <string.h>

const char *const theme_names[THEME_COUNT]={
    "Classic dark","Light paper","Midnight blue","Forest green","Lavender","Amber terminal"
};
// bg, bar, AI, user, text, muted, focus, good, warning, error, input,
// lifted card, shadow. Only indices 0..12 are themed; camera indices
// 16..231 remain the same 216-color cube in every theme.
const uint8_t theme_rgb[THEME_COUNT][UI_COLORS][3]={
 {{16,19,25},{32,37,46},{41,47,57},{37,83,172},{248,250,252},{172,185,201},{99,165,255},{74,222,128},{251,191,36},{252,115,115},{52,59,72},{64,77,98},{5,8,13}},
 {{244,246,250},{222,229,238},{232,237,243},{194,220,250},{22,33,51},{71,87,106},{21,79,165},{0,107,55},{145,75,0},{169,27,37},{211,222,236},{255,255,255},{165,177,194}},
 {{8,17,39},{15,31,63},{24,43,76},{40,70,131},{224,242,255},{158,189,227},{94,205,255},{100,244,188},{255,202,102},{255,141,156},{36,58,92},{43,77,126},{3,8,20}},
 {{15,31,24},{24,46,34},{33,58,43},{44,81,54},{229,255,232},{169,203,174},{118,232,155},{123,244,133},{255,213,110},{255,147,140},{46,68,49},{59,96,65},{6,15,10}},
 {{34,26,48},{51,37,70},{65,48,85},{94,66,129},{250,231,255},{207,182,227},{228,155,255},{142,240,180},{255,213,125},{255,148,178},{76,56,96},{105,77,135},{18,10,33}},
 {{20,19,12},{35,29,17},{46,38,22},{76,56,25},{255,220,147},{213,176,108},{255,192,71},{177,224,114},{255,204,99},{255,139,107},{61,48,25},{89,66,30},{9,7,3}}
};

scrollbar_t scrollbar_geometry(uint16_t track,uint32_t total,uint32_t visible,uint32_t position){
    scrollbar_t out={0,track};
    if(track==0||total<=visible||!total)return out;
    // Content bounds on CE are small; use 32-bit intermediate arithmetic.
    uint32_t length=(uint32_t)track*visible/total;
    if(length<12)length=track<12?track:12;
    if(length>track)length=track;
    uint32_t max=total-visible;
    if(position>max)position=max;
    out.length=(uint16_t)length;
    out.offset=(uint16_t)((uint32_t)(track-length)*position/max);
    return out;
}

static bool read_theme(uint8_t *index){
    uint8_t b[6];uint8_t f=ti_Open("P84THEME","r");
    if(!f)return false;
    bool valid=ti_GetSize(f)==sizeof b&&ti_Read(b,1,sizeof b,f)==sizeof b;
    ti_Close(f);
    if(!valid||memcmp(b,"P84T",4)||b[4]>=THEME_COUNT||(uint8_t)(b[4]^b[5])!=255)return false;
    *index=b[4];return true;
}
uint8_t theme_load(void){uint8_t index=0;read_theme(&index);return index;}
bool theme_save(uint8_t index){
    if(index>=THEME_COUNT)return false;
    uint8_t old;
    if(read_theme(&old)&&old==index){
        uint8_t f=ti_Open("P84THEME","r");
        if(f){bool saved=ti_IsArchived(f)!=0;ti_Close(f);if(saved)return true;}
    }
    uint8_t b[6]={'P','8','4','T',index,(uint8_t)(index^255)};
    uint8_t f=ti_Open("P84THEME","w");
    if(!f)return false;
    bool ok=ti_Write(b,1,sizeof b,f)==sizeof b;
    if(ok)ok=ti_SetArchiveStatus(true,f);
    ti_Close(f);
    return ok&&read_theme(&old)&&old==index;
}

// Independent AppVar so existing theme data survives this upgrade unchanged.
static bool read_display(display_t *out){
    uint8_t b[7];uint8_t f=ti_Open("P84DISP","r");
    if(!f)return false;
    bool valid=ti_GetSize(f)==sizeof b&&ti_Read(b,1,sizeof b,f)==sizeof b;
    ti_Close(f);
    if(!valid||memcmp(b,"P84D",4)||b[4]<1||b[4]>2||b[5]>2||
        (uint8_t)(b[4]^b[5]^0xA5)!=b[6])return false;
    *out=(display_t){b[4],b[5]};return true;
}
display_t display_load(void){
    display_t out={1,1};read_display(&out);return out;
}
bool display_save(display_t value){
    if(value.scale<1||value.scale>2||value.spacing>2)return false;
    display_t old;
    if(read_display(&old)&&old.scale==value.scale&&old.spacing==value.spacing){
        uint8_t f=ti_Open("P84DISP","r");
        if(f){bool saved=ti_IsArchived(f)!=0;ti_Close(f);if(saved)return true;}
    }
    uint8_t b[7]={'P','8','4','D',value.scale,value.spacing,(uint8_t)(value.scale^value.spacing^0xA5)};
    uint8_t f=ti_Open("P84DISP","w");
    if(!f)return false;
    bool ok=ti_Write(b,1,sizeof b,f)==sizeof b;
    if(ok)ok=ti_SetArchiveStatus(true,f);
    ti_Close(f);
    return ok&&read_display(&old)&&old.scale==value.scale&&old.spacing==value.spacing;
}
uint8_t display_gap(display_t value){
    const uint8_t gaps[]={3,7,13};
    return gaps[value.spacing<3?value.spacing:1];
}
uint8_t display_line_height(display_t value){
    return value.scale==2?20:12;
}
