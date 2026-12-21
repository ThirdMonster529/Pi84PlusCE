#include "look.h"
#include <fileioc.h>
#include <string.h>
const uint8_t look_indices[7]={0,3,2,4,6,1,13};
_Static_assert(sizeof(look_t)==143,"appearance layout");
const char *look_name(const look_t *l,uint8_t i){
    return i<THEME_COUNT?theme_names[i]:l->custom[i-THEME_COUNT].name;
}
static int lum(const uint8_t *rgb){return (3*rgb[0]+6*rgb[1]+rgb[2])/10;}
bool look_readable(const custom_t *c){
    int t=lum(c->rgb[3]);
    for(uint8_t i=0;i<7;i++)if(i==0||i==1||i==2||i==5){
        int d=t-lum(c->rgb[i]);if(d<0)d=-d;if(d<65)return false;
    }
    return true;
}
void look_colors(const look_t *l,uint8_t i,uint8_t out[14][3]){
    memcpy(out,theme_rgb[i<THEME_COUNT?i:0],39);
    memcpy(out[13],out[6],3);
    if(i<THEME_COUNT)return;
    const custom_t *c=&l->custom[i-THEME_COUNT];
    if(!look_readable(c))return;
    for(uint8_t j=0;j<7;j++)memcpy(out[look_indices[j]],c->rgb[j],3);
    for(uint8_t j=0;j<3;j++){
        out[5][j]=(out[4][j]*3+out[0][j])/4;
        out[10][j]=(out[1][j]*3+out[4][j])/4;
        out[11][j]=out[10][j];out[12][j]=out[0][j]/2;
    }
    if(lum(out[4])<128)memcpy(out+7,theme_rgb[1]+7,9);
}
void look_defaults(look_t *l){
    memset(l,0,sizeof *l);l->font=l->spacing=l->scrollbar=l->animation=1;
}
void look_encode(const look_t *l,uint8_t *b){
    memcpy(b,"P84L",4);memcpy(b+4,l,sizeof *l);
    memset(b+147,0,4);uint8_t x=0xA5;
    for(uint8_t i=0;i<151;i++)x^=b[i];
    b[151]=x;
}
bool look_decode(look_t *out,const uint8_t *b,uint16_t n){
    if(n!=LOOK_SIZE||memcmp(b,"P84L",4))return false;
    uint8_t x=0xA5;for(uint8_t i=0;i<151;i++)x^=b[i];if(x!=b[151])return false;
    const look_t *l=(const look_t*)(b+4);
    if(l->active>=LOOK_COUNT||l->font>2||l->spacing>2||l->shape>2||l->full>1||l->scrollbar>1||l->animation>1)return false;
    for(uint8_t i=0;i<CUSTOM_COUNT;i++){
        const custom_t *c=&l->custom[i];
        if(c->name[12])return false;
        for(uint8_t j=0;c->name[j];j++)if(c->name[j]<32||c->name[j]>126)return false;
        if(c->name[0]&&!look_readable(c))return false;
    }
    if(!look_name(l,l->active)[0])return false;
    memcpy(out,l,sizeof *out);return true;
}
static bool read_look(look_t *l){
    uint8_t b[LOOK_SIZE],f=ti_Open("P84LOOK","r");if(!f)return false;
    bool ok=ti_GetSize(f)==sizeof b&&ti_Read(b,1,sizeof b,f)==sizeof b;ti_Close(f);
    return ok&&look_decode(l,b,sizeof b);
}
void look_load(look_t *l){
    if(read_look(l))return;
    look_defaults(l);l->active=theme_load();display_t d=display_load();l->font=d.scale;l->spacing=d.spacing;
}
bool look_save(const look_t *l){
    uint8_t b[LOOK_SIZE];look_t check;look_encode(l,b);
    if(!look_decode(&check,b,sizeof b))return false;
    uint8_t f=ti_Open("P84LOOK","w");if(!f)return false;
    bool ok=ti_Write(b,1,sizeof b,f)==sizeof b;
    if(ok)ok=ti_SetArchiveStatus(true,f);
    ti_Close(f);return ok&&read_look(&check)&&!memcmp(&check,l,sizeof *l);
}
