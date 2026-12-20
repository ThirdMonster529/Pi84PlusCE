#include <tice.h>
#include <graphx.h>
#include <keypadc.h>
#include <srldrvce.h>
#include <fileioc.h>
#include "slots.h"
#include "version.h"
#include <usbdrvce.h>
#include <stdint.h>
#include <stdbool.h>
#include <string.h>
#include <stdio.h>
#include <time.h>
#include "protocol.h"
#include "text.h"

#define MSG_COUNT 8
#define MSG_CAP 3000
#define INPUT_CAP 480
#define CHAT_TOP 26
#define CHAT_BOTTOM 210
#define CHAT_H (CHAT_BOTTOM-CHAT_TOP)
#define BUBBLE_TEXT 238
#define LINE_H 12
#define PW 160
#define PH 120
#define COLOR_BG 0
#define COLOR_BAR 1
#define COLOR_AI 2
#define COLOR_USER 3
#define COLOR_WHITE 4
#define COLOR_MUTED 5
#define COLOR_FOCUS 6
#define COLOR_GOOD 7
#define COLOR_WARN 8
#define COLOR_BAD 9
#define COLOR_INPUT 10
#define COLOR_TRANSPARENT 255

typedef enum { SCREEN_CHAT, SCREEN_EDIT, SCREEN_PREVIEW, SCREEN_MENU, SCREEN_INFO } screen_t;
typedef enum { JOB_NONE, JOB_CHAT, JOB_CAPTURE, JOB_OTHER, JOB_UPDATE } job_t;
typedef struct {
    char body[MSG_CAP+1];
    uint16_t len, lines, width, height;
    bool user;
} message_t;
static message_t messages[MSG_COUNT];
static uint8_t count=0;
static struct { uint8_t width,height,data[PW*PH]; } preview_image;
#define preview (preview_image.data)
static uint16_t preview_received;
static bool preview_started, photo_attached;
static char input[INPUT_CAP+1];
static uint16_t input_len, cursor;
static uint8_t typing_mode; // 0 lower, 1 upper, 2 numeric
static bool symbol_mode;
static screen_t screen=SCREEN_CHAT;
static uint8_t selection=1, preview_select=1, menu_select=0;
static int scroll=0;
static bool follow=true, dirty=true, exiting=false;
static char status[24]="NO USB";
static char detail[96]="Waiting for Pi";
static char setup_ssid[40]="", setup_password[40]="";
static char notice[112]="";
static bool pi_seen, ai_ready, usb_open;
static job_t job=JOB_NONE;
static uint16_t request_seq=0, active_id=0;
static clock_t last_status, last_hello, last_progress, last_draw,last_update_check;
static srl_device_t serial_device;
static usb_device_t pending_device;
static uint8_t serial_buffer[4096], tx_buf[P_FRAME];
static uint16_t tx_len, tx_pos;
static parser_t parser;
static bool update_checked=false,update_install=false;
static uint8_t update_handle=0;
static uint16_t update_received=0;
static uint32_t update_crc;
static slot_record update_record;
#define INACTIVE_SLOT (1-PI84_SLOT)
static uint8_t rx_buf[512];

static bool elapsed(clock_t then, unsigned long ms) {
    return (uint32_t)(clock()-then) >= (uint32_t)((ms*CLOCKS_PER_SEC)/1000UL);
}
static void text_at(const char *s,int x,int y,uint8_t color) {
    gfx_SetTextFGColor(color); gfx_PrintStringXY(s,x,y);
}
static void rect(int x,int y,int w,int h,uint8_t color) {
    if(w<=0 || h<=0) return;
    gfx_SetColor(color); gfx_FillRectangle(x,y,w,h);
}
static void outline(int x,int y,int w,int h,uint8_t color) {
    gfx_SetColor(color); gfx_Rectangle(x,y,w,h);
}
static void rounded(int x,int y,int w,int h,uint8_t c) {
    // Small pixel-rounded corners, compatible with GraphX clipping.
    rect(x+3,y,w-6,h,c); rect(x,y+3,w,h-6,c);
    rect(x+1,y+1,w-2,h-2,c);
}
static void camera_icon(int x,int y,uint8_t col) {
    outline(x,y+3,16,10,col);
    rect(x+5,y+1,6,2,col);
    gfx_SetColor(col); gfx_Circle(x+8,y+8,3);
}
static uint16_t char_width(char c) { return (uint16_t)gfx_GetCharWidth(c); }
static void measure(message_t *m) {
    uint16_t pos=0; m->lines=0; m->width=0;
    do {
        line_t l=text_line(m->body,m->len,pos,BUBBLE_TEXT,char_width);
        if(l.width>m->width) m->width=l.width;
        ++m->lines; pos=l.next;
    } while(pos<m->len);
    if(m->len && m->body[m->len-1]=='\n') ++m->lines;
    m->height=m->lines*LINE_H+10;
}
static int content_height(void) {
    int total=8;
    for(uint8_t i=0;i<count;i++) total+=messages[i].height+7;
    if(job==JOB_CHAT && count && messages[count-1].len==0) total+=0;
    return total;
}
static int max_scroll(void) {
    int total=content_height()-CHAT_H; return total>0?total:0;
}
static void clamp_scroll(void) {
    int max=max_scroll();
    if(follow || scroll>max) scroll=max;
    if(scroll<0) scroll=0;
}
static message_t *add_message(bool user,const char *text) {
    if(count==MSG_COUNT) {
        if(!follow) scroll-=messages[0].height+7;
        memmove(messages,messages+1,(MSG_COUNT-1)*sizeof(message_t));
        count--;
    }
    message_t *m=&messages[count++];
    m->user=user; m->len=(uint16_t)strlen(text);
    if(m->len>MSG_CAP) m->len=MSG_CAP;
    memcpy(m->body,text,m->len); m->body[m->len]=0;
    measure(m); clamp_scroll(); dirty=true;
    return m;
}
static void append_reply(const uint8_t *data,uint16_t n) {
    if(!count || messages[count-1].user) return;
    message_t *m=&messages[count-1];
    if(n>MSG_CAP-m->len) n=MSG_CAP-m->len;
    for(uint16_t i=0;i<n;i++) {
        uint8_t c=data[i];
        m->body[m->len++]=(c=='\n'||(c>=32&&c<=126))?(char)c:'?';
    }
    m->body[m->len]=0; measure(m); clamp_scroll(); dirty=true;
}
static void note(const char *s) { snprintf(notice,sizeof notice,"%s",s); dirty=true; }
static void copy_ascii(char *dest,size_t cap,const uint8_t *src,uint16_t n) {
    size_t i=0;
    while(i+1<cap && i<n) {
        uint8_t c=src[i];
        dest[i++]=(c>=32&&c<=126)?(char)c:'?';
    }
    dest[i]=0;
}
static void draw_line(const char *body,line_t l,int x,int y,uint8_t color) {
    char out[256];
    uint16_t n=l.end-l.start;
    if(n>=sizeof out) n=sizeof out-1;
    memcpy(out,body+l.start,n); out[n]=0;
    text_at(out,x,y,color);
}
static void palette(void) {
    static uint16_t p[256];
    static const uint8_t rgb[][3]={
        {16,19,25},{32,37,46},{41,47,57},{37,99,235},{248,250,252},
        {161,174,193},{99,165,255},{74,222,128},{251,191,36},{252,115,115},{52,59,72}
    };
    for(uint8_t i=0;i<sizeof rgb/sizeof rgb[0];i++)
        p[i]=gfx_RGBTo1555(rgb[i][0],rgb[i][1],rgb[i][2]);
    for(uint8_t r=0;r<6;r++) for(uint8_t g=0;g<6;g++) for(uint8_t b=0;b<6;b++)
        p[16+36*r+6*g+b]=gfx_RGBTo1555(r*51,g*51,b*51);
    gfx_SetPalette(p,sizeof p,0);
}
static void header(const char *title) {
    rect(0,0,320,CHAT_TOP,COLOR_BAR); text_at(title,9,9,COLOR_WHITE);
    uint8_t col=ai_ready?COLOR_GOOD:(pi_seen?COLOR_WARN:COLOR_MUTED);
    int sx=310-(int)gfx_GetStringWidth(status);
    gfx_SetColor(col); gfx_FillCircle(sx-8,13,3); text_at(status,sx,9,col);
}
static void draw_chat(void) {
    clamp_scroll();
    gfx_SetClipRegion(0,CHAT_TOP,315,CHAT_BOTTOM);
    int y=CHAT_TOP+7-scroll;
    if(!count) {
        text_at("Start a conversation",99,79,COLOR_WHITE);
        text_at("Select message or camera.",76,96,COLOR_MUTED);
        text_at("MODE: settings",111,114,COLOR_MUTED);
    }
    for(uint8_t i=0;i<count;i++) {
        message_t *m=&messages[i];
        int w=m->width+18; if(w<44) w=44;
        int x=m->user?308-w:9;
        if(y+m->height>CHAT_TOP && y<CHAT_BOTTOM) {
            rounded(x,y,w,m->height,m->user?COLOR_USER:COLOR_AI);
            uint16_t pos=0; int ly=y+6;
            if(!m->len && !m->user && job==JOB_CHAT) {
                text_at("...",x+9,ly,COLOR_WHITE);
            } else {
                while(pos<m->len) {
                    line_t l=text_line(m->body,m->len,pos,BUBBLE_TEXT,char_width);
                    if(ly>=CHAT_TOP && ly+8<=CHAT_BOTTOM)
                        draw_line(m->body,l,x+9,ly,COLOR_WHITE);
                    ly+=LINE_H; pos=l.next;
                }
            }
        }
        y+=m->height+7;
    }
    gfx_SetClipRegion(0,0,320,240);
    header("Pi84");
    int max=max_scroll();
    if(max>0) {
        rect(316,CHAT_TOP+2,2,CHAT_H-4,COLOR_INPUT);
        int thumb=(CHAT_H-4)*CHAT_H/content_height(); if(thumb<12) thumb=12;
        rect(316,CHAT_TOP+2+(int)((long)scroll*(CHAT_H-4-thumb)/max),2,thumb,COLOR_MUTED);
    }
    rect(0,CHAT_BOTTOM,320,30,COLOR_BAR);
    rounded(5,215,30,20,COLOR_INPUT);
    if(selection==0) outline(5,214,30,22,COLOR_FOCUS);
    camera_icon(12,218,COLOR_WHITE);
    rounded(40,215,275,20,COLOR_INPUT);
    if(selection==1) outline(40,214,275,22,COLOR_FOCUS);
    const char *label=job==JOB_CAPTURE?"Capturing photo...":
        job==JOB_CHAT?"Receiving reply... CLEAR: stop":
        job==JOB_UPDATE?"Checking / receiving update...":
        job==JOB_OTHER?"Working...":
        notice[0]?notice:photo_attached?"Photo attached - type message":
        !pi_seen?"Waiting for Pi...":!ai_ready?"MODE: connection / setup":"Type a message...";
    // Fit the status in the input field without letting it overwrite the border.
    char clipped[112]; size_t i=0; unsigned int width=0;
    while(label[i] && i<sizeof clipped-1 && width+char_width(label[i])<258) {
        width+=char_width(label[i]); clipped[i]=label[i]; i++;
    }
    clipped[i]=0;
    text_at(clipped,48,221,notice[0]?COLOR_WARN:COLOR_MUTED);
}
static void footer_button(int x,int w,const char *s,bool active) {
    rounded(x,213,w,22,COLOR_INPUT);
    if(active) outline(x,212,w,24,COLOR_FOCUS);
    text_at(s,x+(w-(int)gfx_GetStringWidth(s))/2,220,COLOR_WHITE);
}
static void draw_preview(void) {
    header("Photo preview");
    // Map the portable 216-color preview palette directly into GraphX.
    preview_image.width=PW; preview_image.height=PH;
    gfx_Sprite_NoClip((gfx_sprite_t *)&preview_image,80,38);
    outline(79,37,PW+2,PH+2,COLOR_MUTED);
    text_at("Preview only - full image sent",74,170,COLOR_MUTED);
    text_at("LEFT/RIGHT then ENTER",92,186,COLOR_MUTED);
    rect(0,CHAT_BOTTOM,320,30,COLOR_BAR);
    footer_button(5,100,"Retake",preview_select==0);
    footer_button(110,100,"Accept",preview_select==1);
    footer_button(215,100,"Cancel",preview_select==2);
}
static void draw_edit(void) {
    header(photo_attached?"Photo message":"New message");
    rounded(7,34,306,145,COLOR_AI);
    uint16_t pos=0, lines=0, caret_line=0;
    int caret_x=0;
    // Find cursor's display line and scroll editor to keep it visible.
    do {
        line_t l=text_line(input,input_len,pos,282,char_width);
        if(cursor>=l.start && (cursor<l.next || (l.next==input_len && cursor==input_len))) {
            caret_line=lines; caret_x=0;
            for(uint16_t i=l.start;i<cursor&&i<l.end;i++) caret_x+=char_width(input[i]);
        }
        ++lines; pos=l.next;
    } while(pos<input_len);
    uint16_t first=caret_line>10?caret_line-10:0;
    pos=0; lines=0;
    do {
        line_t l=text_line(input,input_len,pos,282,char_width);
        if(lines>=first && lines<first+11)
            draw_line(input,l,16,42+(lines-first)*LINE_H,COLOR_WHITE);
        lines++; pos=l.next;
    } while(pos<input_len);
    if(caret_line>=first) rect(16+caret_x,41+(caret_line-first)*LINE_H,1,10,COLOR_FOCUS);
    const char *mode=symbol_mode?"Symbols (2nd)":typing_mode==0?"abc":typing_mode==1?"ABC":"123";
    text_at(mode,10,186,COLOR_FOCUS);
    text_at("ALPHA: abc/ABC/123  2nd: symbols",68,186,COLOR_MUTED);
    char size[22]; snprintf(size,sizeof size,"%u/%u",(unsigned)input_len,INPUT_CAP);
    text_at(size,10,201,COLOR_MUTED);
    text_at("DEL: erase   CLEAR: cancel",92,201,COLOR_MUTED);
    rect(0,CHAT_BOTTOM,320,30,COLOR_BAR);
    footer_button(5,310,photo_attached?"ENTER: send photo + message":"ENTER: send message",true);
}
static const char *menu_items[]={"Connection information","Start Wi-Fi / API setup","New conversation","Check calculator update","Exit Pi84"};
static void draw_menu(void) {
    header("Settings");
    for(uint8_t i=0;i<5;i++) {
        int y=33+i*33; rounded(10,y,300,28,COLOR_AI);
        if(menu_select==i) outline(10,y,300,28,COLOR_FOCUS);
        text_at(menu_items[i],21,y+11,COLOR_WHITE);
    }
    text_at("UP/DOWN  ENTER  CLEAR: back",73,224,COLOR_MUTED);
}
static void draw_info(void) {
    header("Connection");
    text_at("USB link",12,40,COLOR_MUTED); text_at(pi_seen?"Pi84 connected":"Waiting for Pi",12,54,COLOR_WHITE);
    text_at(status,12,74,COLOR_FOCUS); text_at(detail,12,89,COLOR_MUTED);
    if(setup_ssid[0]) {
        text_at("Join this Wi-Fi on your phone:",12,112,COLOR_WHITE);
        text_at(setup_ssid,12,127,COLOR_FOCUS);
        text_at("Password:",12,142,COLOR_MUTED); text_at(setup_password,84,142,COLOR_WHITE);
        text_at("Portal: http://10.42.0.1",12,157,COLOR_WHITE);
        text_at("If the portal does not open, type the URL.",12,174,COLOR_MUTED);
    } else text_at("MODE > Wi-Fi / API setup to configure.",12,120,COLOR_MUTED);
    text_at("CLEAR: back",118,224,COLOR_MUTED);
}
static void draw(void) {
    gfx_FillScreen(COLOR_BG);
    switch(screen) {
        case SCREEN_CHAT:draw_chat();break;
        case SCREEN_EDIT:draw_edit();break;
        case SCREEN_PREVIEW:draw_preview();break;
        case SCREEN_MENU:draw_menu();break;
        case SCREEN_INFO:draw_info();break;
    }
    gfx_SwapDraw();
    dirty=false;last_draw=clock();
}

static uint16_t next_id(void) { if(++request_seq==0) ++request_seq;return request_seq; }
static bool queue_packet(uint8_t kind,uint16_t id,const void *data,uint16_t n) {
    if(!usb_open || tx_pos<tx_len) return false;
    tx_len=packet_encode(tx_buf,kind,id,data,n);tx_pos=0;
    return tx_len!=0;
}
static bool begin(uint8_t kind,const void *bytes,uint16_t len,job_t type) {
    if(!pi_seen) { note("Pi not connected");return false; }
    if(job!=JOB_NONE) { note("Wait for current request");return false; }
    uint16_t id=next_id();
    if(!queue_packet(kind,id,bytes,len)) { note("USB busy - try again");return false; }
    active_id=id;job=type;last_progress=clock();notice[0]=0;dirty=true;
    return true;
}
static void abort_update(void) {
    if(update_handle){ti_Close(update_handle);update_handle=0;ti_DeleteVar(slot_program(INACTIVE_SLOT),OS_TYPE_PROT_PRGM);}
    update_received=0;
}
static uint32_t read32(const uint8_t *b){return (uint32_t)b[0]|((uint32_t)b[1]<<8)|((uint32_t)b[2]<<16)|((uint32_t)b[3]<<24);}
static void check_update(void) {
    uint8_t b[5]={PI84_SLOT,(uint8_t)PI84_VERSION,(uint8_t)(PI84_VERSION>>8),(uint8_t)(PI84_VERSION>>16),(uint8_t)(PI84_VERSION>>24)};
    if(begin(P_UPDATE_CHECK,b,sizeof b,JOB_UPDATE)){update_checked=true;last_update_check=clock();}
}
static void job_failure(const char *why) {
    if(job==JOB_UPDATE)abort_update();
    if(job==JOB_CHAT) {
        if(count && !messages[count-1].user && messages[count-1].len)
            append_reply((const uint8_t*)"\n",1);
        append_reply((const uint8_t*)why,(uint16_t)strlen(why));
    }
    job=JOB_NONE;active_id=0;preview_started=false;preview_received=0;
    if(screen==SCREEN_PREVIEW) screen=SCREEN_CHAT;
    note(why);
}
static void disconnected(void) {
    if(usb_open) { usb_open=false;srl_Close(&serial_device); }
    if(pending_device) { usb_UnrefDevice(pending_device);pending_device=NULL; }
    parser.used=tx_len=tx_pos=0; pi_seen=false;ai_ready=false;photo_attached=false;update_checked=false;
    setup_ssid[0]=setup_password[0]=0;
    strcpy(status,"NO USB");strcpy(detail,"Waiting for Pi");
    if(job!=JOB_NONE) job_failure("USB disconnected");
    if(screen==SCREEN_PREVIEW) screen=SCREEN_CHAT;
    dirty=true;
}
static usb_error_t usb_event(usb_event_t e,void *data,usb_callback_data_t *cb) {
    usb_error_t err=srl_UsbEventCallback(e,data,cb);
    if(err!=USB_SUCCESS) return err;
    if(e==USB_HOST_CONFIGURE_EVENT && (usb_GetRole()&USB_ROLE_DEVICE)) {
        usb_device_t dev=usb_FindDevice(NULL,NULL,USB_SKIP_HUBS);
        if(dev && !usb_open && !pending_device) pending_device=usb_RefDevice(dev);
    }
    if(e==USB_DEVICE_DISCONNECTED_EVENT) {
        if((usb_open&&data==serial_device.dev)||data==pending_device) disconnected();
    }
    return USB_SUCCESS;
}
static void status_packet(const uint8_t *data,uint16_t n) {
    char state[24],desc[96],ssid[40]="",pw[40]="";
    uint16_t line=0;
    while(line<n&&data[line]!='\n') line++;
    copy_ascii(state,sizeof state,data,line);
    uint16_t start=line<n?line+1:line, end=start;
    while(end<n && data[end]!='\n') end++;
    copy_ascii(desc,sizeof desc,data+start,end-start);
    if(!strcmp(state,"SETUP")) {
        copy_ascii(ssid,sizeof ssid,data+start,end-start);
        if(end<n) copy_ascii(pw,sizeof pw,data+end+1,n-end-1);
        strcpy(desc,"Join setup Wi-Fi");
    }
    bool ready=!strcmp(state,"READY");
    if(!pi_seen||strcmp(status,state)||strcmp(detail,desc)||strcmp(setup_ssid,ssid)||strcmp(setup_password,pw)) {
        if(!strcmp(state,"SETUP") && strcmp(status,"SETUP") && screen==SCREEN_CHAT && job==JOB_NONE)
            screen=SCREEN_INFO;
        snprintf(status,sizeof status,"%s",ready?"READY":state);
        snprintf(detail,sizeof detail,"%s",desc);
        strcpy(setup_ssid,ssid);strcpy(setup_password,pw);dirty=true;
    }
    ai_ready=ready;pi_seen=true;last_status=clock();
}
static void packet(uint8_t kind,uint16_t id,const uint8_t *data,uint16_t n) {
    if(kind==P_STATUS && id==0) { status_packet(data,n);return; }
    if(!active_id||id!=active_id) return;
    last_progress=clock();
    if(kind==P_ERROR) {
        char error[112];copy_ascii(error,sizeof error,data,n);job_failure(error);return;
    }
    if(job==JOB_UPDATE) {
        if(kind==P_UPDATE_NONE){if(n==4&&!memcmp(data,"WAIT",4))update_checked=false;job=JOB_NONE;active_id=0;dirty=true;return;}
        if(kind==P_UPDATE_BEGIN) {
            if(n!=11||data[0]!=INACTIVE_SLOT||update_handle){job_failure("Invalid update header");return;}
            update_record.version=read32(data+1);
            update_record.size=(uint16_t)(data[5]|((uint16_t)data[6]<<8));
            update_record.crc=read32(data+7);
            if(update_record.version<=PI84_VERSION||update_record.version>0xffffffUL||update_record.size<4||update_record.size>MAX_PROGRAM){job_failure("Invalid update version/size");return;}
            slot_record prior;
            // An older slot selected in recovery mode must not overwrite the newer verified slot.
            if(slot_read(INACTIVE_SLOT,&prior)&&prior.version>=update_record.version&&slot_check(INACTIVE_SLOT,&prior)){
                job_failure("Update already installed; launch PI84");return;
            }
            if(!slot_invalidate(INACTIVE_SLOT)){job_failure("Cannot clear inactive slot marker");return;}
            update_handle=ti_OpenVar(slot_program(INACTIVE_SLOT),"w+",OS_TYPE_PROT_PRGM);
            if(!update_handle){job_failure("Insufficient RAM for update");return;}
            update_received=0;update_crc=0xffffffffUL;
            note("Receiving calculator update");
        } else if(kind==P_UPDATE_DATA) {
            if(!update_handle||n<3){job_failure("Invalid update chunk");return;}
            uint16_t offset=(uint16_t)(data[0]|((uint16_t)data[1]<<8));
            uint16_t amount=n-2;
            if(offset!=update_received||amount>update_record.size-update_received||
                (!offset&&(amount<2||data[2]!=0xef||data[3]!=0x7b))||
                ti_Write(data+2,1,amount,update_handle)!=amount){job_failure("Update write failed");return;}
            update_crc=crc32_update(update_crc,data+2,amount);update_received+=amount;
            snprintf(notice,sizeof notice,"Updating: %u / %u bytes",(unsigned)update_received,(unsigned)update_record.size);dirty=true;
        } else if(kind==P_UPDATE_END) {
            if(!update_handle||update_received!=update_record.size||(update_crc^0xffffffffUL)!=update_record.crc){job_failure("Update checksum failed");return;}
            ti_Close(update_handle);update_handle=0;
            if(!slot_check(INACTIVE_SLOT,&update_record)){job_failure("Update readback failed");return;}
            // Do flash archiving only after stopping graphics and USB; the active slot is untouched.
            update_install=true;job=JOB_NONE;active_id=0;exiting=true;
        }
        return;
    }
    if(kind==P_CHUNK && job==JOB_CHAT) append_reply(data,n);
    else if(kind==P_DONE && job!=JOB_CAPTURE) {
        if(job==JOB_CHAT) {
            photo_attached=false;
            if(count&&!messages[count-1].len) append_reply((const uint8_t*)"No text returned.",(uint16_t)strlen("No text returned."));
        }
        job=JOB_NONE;active_id=0;dirty=true;
    } else if(kind==P_PREVIEW_BEGIN && job==JOB_CAPTURE) {
        preview_received=0;
        preview_started=n==2&&data[0]==PW&&data[1]==PH;
    } else if(kind==P_PREVIEW_DATA && job==JOB_CAPTURE && preview_started) {
        if(n<2) {preview_started=false;return;}
        uint16_t offset=(uint16_t)(data[0]|((uint16_t)data[1]<<8));
        if(offset!=preview_received||n-2>sizeof preview-preview_received) {preview_started=false;return;}
        // Only the 216-colour cube is accepted, never UI palette entries.
        for(uint16_t i=2;i<n;i++) preview[preview_received++]=(data[i]>=16&&data[i]<=231)?data[i]:16;
    } else if(kind==P_PREVIEW_END && job==JOB_CAPTURE) {
        if(!preview_started||preview_received!=sizeof preview) {job_failure("Incomplete photo preview");return;}
        job=JOB_NONE;active_id=0;preview_select=1;screen=SCREEN_PREVIEW;dirty=true;
    }
}
static void service_usb(void) {
    usb_HandleEvents();
    if(pending_device && !usb_open) {
        usb_device_t dev=pending_device;pending_device=NULL;
        srl_error_t err=srl_Open(&serial_device,dev,serial_buffer,sizeof serial_buffer,SRL_INTERFACE_ANY,115200);
        usb_UnrefDevice(dev);
        if(err==SRL_SUCCESS) {usb_open=true;last_hello=clock()-3*CLOCKS_PER_SEC;strcpy(status,"LINK");dirty=true;}
    }
    if(!usb_open) return;
    if(tx_pos<tx_len) {
        int written=srl_Write(&serial_device,tx_buf+tx_pos,tx_len-tx_pos);
        if(written<0) {disconnected();return;}
        tx_pos+=(uint16_t)written;
    }
    for(uint8_t i=0;i<8;i++) {
        int bytes=srl_Read(&serial_device,rx_buf,sizeof rx_buf);
        if(bytes<0){disconnected();return;}
        if(!bytes) break;
        parser_feed(&parser,rx_buf,(size_t)bytes,packet);
    }
    if(pi_seen && elapsed(last_status,9000)) {
        pi_seen=ai_ready=false;photo_attached=false;update_checked=false;
        if(screen==SCREEN_PREVIEW) screen=SCREEN_CHAT;
        strcpy(status,"NO PI");
        if(job!=JOB_NONE) job_failure("Pi stopped responding");
        dirty=true;
    }
    if(pi_seen&&!update_checked&&job==JOB_NONE&&screen==SCREEN_CHAT&&!photo_attached&&tx_pos==tx_len&&(!last_update_check||elapsed(last_update_check,15000))) check_update();
    if(elapsed(last_hello,2000) && tx_pos==tx_len) {
        if(queue_packet(P_HELLO,0,"PI84/1",6)) last_hello=clock();
    }
    if(job!=JOB_NONE && elapsed(last_progress,100000)) {
        queue_packet(P_CANCEL,active_id,NULL,0);
        job_failure("Request timed out");
    }
}
typedef struct {kb_lkey_t key;char alpha;char number;char symbol;} keymap_t;
static const keymap_t keys[]={
 {kb_KeyMath,'a',0,'['},{kb_KeyApps,'b',0,']'},{kb_KeyPrgm,'c',0,'{'},{kb_KeyVars,'d',0,'}'},
 {kb_KeyRecip,'e',0,'<'},{kb_KeySin,'f',0,'>'},{kb_KeyCos,'g',0,'='},{kb_KeyTan,'h',0,'!'},
 {kb_KeyPower,'i','^','?'},{kb_KeySquare,'j',0,':'},{kb_KeyComma,'k',',',';'},{kb_KeyLParen,'l','(','('},
 {kb_KeyRParen,'m',')',')'},{kb_KeyDiv,'n','/','/'},{kb_KeyLog,'o',0,'@'},{kb_Key7,'p','7','7'},
 {kb_Key8,'q','8','8'},{kb_Key9,'r','9','9'},{kb_KeyMul,'s','*','*'},{kb_KeyLn,'t',0,'#'},
 {kb_Key4,'u','4','4'},{kb_Key5,'v','5','5'},{kb_Key6,'w','6','6'},{kb_KeySub,'x','-','-'},
 {kb_KeySto,'y',0,'_'},{kb_Key1,'z','1','1'},{kb_Key2,0,'2','2'},{kb_Key3,0,'3','3'},
 {kb_KeyAdd,0,'+','+'},{kb_Key0,' ','0',' '},{kb_KeyDecPnt,':','.', '.'},{kb_KeyChs,'?', '-', '\''}
};
static void reset_input(void) {input_len=cursor=0;input[0]=0;typing_mode=0;symbol_mode=false;}
static void open_edit(void) {reset_input();screen=SCREEN_EDIT;dirty=true;}
static void insert_char(char c) {
    if(!c||input_len>=INPUT_CAP) return;
    memmove(input+cursor+1,input+cursor,input_len-cursor+1);
    input[cursor++]=c;input_len++;dirty=true;
}
static void send_input(void) {
    if(!input_len&&!photo_attached) return;
    if(!ai_ready){note("AI offline - open setup");screen=SCREEN_CHAT;return;}
    if(!begin(photo_attached?P_IMAGE_CHAT:P_CHAT,input,input_len,JOB_CHAT)) {screen=SCREEN_CHAT;return;}
    follow=true;
    char bubble[INPUT_CAP+16];
    snprintf(bubble,sizeof bubble,"%s%s",photo_attached?"[Photo] ":"",input);
    add_message(true,bubble);add_message(false,"");
    reset_input();screen=SCREEN_CHAT;dirty=true;
}
static void drop_photo(void) {
    photo_attached=false;
    if(job==JOB_NONE && pi_seen) begin(P_DISCARD,NULL,0,JOB_OTHER);
}
static void press(kb_lkey_t key) {
    dirty=true;
    if(screen==SCREEN_CHAT) {
        notice[0]=0;
        if(key==kb_KeyLeft) selection=0;
        else if(key==kb_KeyRight) selection=1;
        else if(key==kb_KeyUp) {follow=false;scroll-=28;clamp_scroll();}
        else if(key==kb_KeyDown) {scroll+=28;clamp_scroll();follow=scroll>=max_scroll();}
        else if(key==kb_KeyMode) {screen=SCREEN_MENU;menu_select=0;}
        else if(key==kb_KeyClear) {
            if(job!=JOB_NONE) {
                if(queue_packet(P_CANCEL,active_id,NULL,0)) job_failure("Cancelled");
                else note("USB busy - press CLEAR again");
            } else if(photo_attached) drop_photo();
            else {screen=SCREEN_MENU;menu_select=4;}
        } else if(key==kb_KeyEnter && job==JOB_NONE) {
            if(selection==0) {
                if(!ai_ready) note("AI offline - MODE for setup");
                else if(begin(P_CAPTURE,NULL,0,JOB_CAPTURE)) {photo_attached=false;preview_received=0;}
            } else if(ai_ready) open_edit();
            else note("AI offline - MODE for setup");
        }
    } else if(screen==SCREEN_MENU) {
        if(key==kb_KeyUp&&menu_select) menu_select--;
        else if(key==kb_KeyDown&&menu_select<4) menu_select++;
        else if(key==kb_KeyClear||key==kb_KeyMode) screen=SCREEN_CHAT;
        else if(key==kb_KeyEnter) {
            if(menu_select==0) screen=SCREEN_INFO;
            else if(menu_select==1) {
                if(begin(P_SETUP,NULL,0,JOB_OTHER)) {screen=SCREEN_INFO;note("Starting setup");}
                else screen=SCREEN_CHAT;
            } else if(menu_select==2) {
                if(begin(P_NEW_CHAT,NULL,0,JOB_OTHER)) {
                    count=0;scroll=0;follow=true;photo_attached=false;screen=SCREEN_CHAT;
                } else screen=SCREEN_CHAT;
            } else if(menu_select==3) {update_checked=false;last_update_check=0;screen=SCREEN_CHAT;}
            else exiting=true;
        }
    } else if(screen==SCREEN_INFO) {
        if(key==kb_KeyClear||key==kb_KeyMode||key==kb_KeyEnter) screen=SCREEN_CHAT;
    } else if(screen==SCREEN_PREVIEW) {
        if(key==kb_KeyLeft&&preview_select) preview_select--;
        else if(key==kb_KeyRight&&preview_select<2) preview_select++;
        else if(key==kb_KeyClear) {drop_photo();screen=SCREEN_CHAT;}
        else if(key==kb_KeyEnter) {
            if(preview_select==0) {if(begin(P_CAPTURE,NULL,0,JOB_CAPTURE)) screen=SCREEN_CHAT;}
            else if(preview_select==1) {photo_attached=true;selection=1;open_edit();}
            else {drop_photo();screen=SCREEN_CHAT;}
        }
    } else if(screen==SCREEN_EDIT) {
        if(key==kb_KeyEnter) send_input();
        else if(key==kb_KeyClear){if(photo_attached) drop_photo();screen=SCREEN_CHAT;}
        else if(key==kb_KeyLeft){if(cursor) cursor--;}
        else if(key==kb_KeyRight){if(cursor<input_len)cursor++;}
        else if(key==kb_KeyUp)cursor=0;
        else if(key==kb_KeyDown)cursor=input_len;
        else if(key==kb_KeyDel&&cursor){
            memmove(input+cursor-1,input+cursor,input_len-cursor+1);--cursor;--input_len;
        } else if(key==kb_KeyAlpha){typing_mode=(typing_mode+1)%3;symbol_mode=false;}
        else if(key==kb_Key2nd) symbol_mode=!symbol_mode;
        else for(uint8_t i=0;i<sizeof keys/sizeof keys[0];i++) if(key==keys[i].key) {
            char c=symbol_mode?keys[i].symbol:typing_mode==2?keys[i].number:keys[i].alpha;
            if(typing_mode==1&&!symbol_mode&&c>='a'&&c<='z') c-=32;
            insert_char(c);break;
        }
    }
}
static kb_lkey_t read_key(void) {
    kb_Scan();
    // Prioritize navigation and control keys when multiple keys are pressed.
    static const kb_lkey_t control[]={kb_KeyClear,kb_KeyEnter,kb_KeyUp,kb_KeyDown,kb_KeyLeft,kb_KeyRight,kb_KeyMode,kb_KeyDel,kb_KeyAlpha,kb_Key2nd};
    for(uint8_t i=0;i<sizeof control/sizeof control[0];i++) if(kb_IsDown(control[i])) return control[i];
    for(uint8_t i=0;i<sizeof keys/sizeof keys[0];i++) if(kb_IsDown(keys[i].key)) return keys[i].key;
    return 0;
}
int main(void) {
    gfx_Begin();palette();gfx_SetDrawBuffer();
    gfx_SetTextTransparentColor(COLOR_TRANSPARENT);
    gfx_SetTextBGColor(COLOR_TRANSPARENT);
    gfx_SetTextConfig(gfx_text_clip);
    gfx_SetTextScale(1,1);
    usb_error_t err=usb_Init(usb_event,NULL,srl_GetCDCStandardDescriptors(),USB_DEFAULT_INIT_FLAGS);
    if(err!=USB_SUCCESS) {strcpy(status,"USB ERROR");note("USB init failed - relaunch");}
    kb_lkey_t previous=0;clock_t repeat=clock();bool repeating=false;
    // Ignore the Enter key used to launch the program.
    while(read_key()) {if(err==USB_SUCCESS) service_usb();}
    while(!exiting) {
        if(err==USB_SUCCESS) service_usb();
        kb_lkey_t key=read_key();
        if(key!=previous) {if(key) press(key);previous=key;repeat=clock();repeating=false;}
        else if(key&&(key==kb_KeyUp||key==kb_KeyDown||key==kb_KeyLeft||key==kb_KeyRight||key==kb_KeyDel)
                &&elapsed(repeat,repeating?80:350)) {press(key);repeat=clock();repeating=true;}
        if(dirty && elapsed(last_draw,45)) draw();
    }
    if(err==USB_SUCCESS) {disconnected();usb_Cleanup();}
    gfx_End();kb_Reset();
    if(update_install) {
        os_ClrHome();printf("Installing Pi84 update...\nDo not power off.\n");
        if(slot_commit(INACTIVE_SLOT,&update_record)) {
            os_ClrHome();printf("Update installed.\nLaunching Pi84...\n");
            os_RunPrgm("PI84",NULL,0,NULL);
            printf("Open PI84 again.\n");
        } else {printf("Update did not install.\nPrevious slot retained.\n");}
    }
    return 0;
}
