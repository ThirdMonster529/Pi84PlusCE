#include <tice.h>
#include <graphx.h>
#include <keypadc.h>
#include <srldrvce.h>
#include <fileioc.h>
#include "slots.h"
#include "handoff.h"
#include "update_prompt.h"
#include "version.h"
#include <usbdrvce.h>
#include <stdint.h>
#include <stdbool.h>
#include <string.h>
#include <stdio.h>
#include <time.h>
#include "protocol.h"
#include "text.h"
#include "guide.h"
#include "music_art.h"
#include "terminal_ui.h"
#include "release_notes.h"
#include "ui.h"
#include "look.h"
#include "small_font.h"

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
#define COLOR_LIFTED 11
#define COLOR_SHADOW 12
#define COLOR_HIGHLIGHT 13
#define COLOR_SWATCH 14
#define COLOR_TRANSPARENT 255

typedef enum { SCREEN_CHAT, SCREEN_EDIT, SCREEN_PREVIEW, SCREEN_MENU, SCREEN_INFO, SCREEN_PREF, SCREEN_LIST, SCREEN_USAGE, SCREEN_LIVE, SCREEN_TOKEN, SCREEN_UPDATE, SCREEN_GUIDE, SCREEN_RELEASE_NOTES, SCREEN_THEME, SCREEN_SETUP_CONFIRM, SCREEN_DISPLAY, SCREEN_SYSTEM, SCREEN_POWER, SCREEN_POWER_CONFIRM, SCREEN_POWER_RESULT, SCREEN_TOOLS, SCREEN_COLOR, SCREEN_HOME, SCREEN_TERMINAL, SCREEN_AI_HOME, SCREEN_SETTINGS, SCREEN_HELP } screen_t;
typedef enum { JOB_NONE, JOB_CHAT, JOB_CAPTURE, JOB_OTHER, JOB_UPDATE, JOB_PAGE, JOB_LIST, JOB_PREF, JOB_USAGE, JOB_LIVE, JOB_RENAME, JOB_SYSTEM, JOB_POWER, JOB_TOOL, JOB_LOOK, JOB_TERMINAL } job_t;
typedef struct {
    char body[MSG_CAP+1];
    uint16_t len, lines, width, height;
    bool user, photo;
    uint32_t id;
} message_t;
static message_t messages[MSG_COUNT];
static uint8_t count=0;
static struct { uint8_t width,height,data[PW*PH]; } preview_image;
#define preview (preview_image.data)
static uint16_t preview_received, preview_expected;
static bool camera_capable, live_fast=true, live_magnify;
static bool live_valid, live_exit, live_shutter, saved_photo_view, live_zoom=true;
static clock_t last_live;
static bool modern, page_ready, reload_page, page_more, list_more, list_refresh;
static bool selecting, confirm_delete, menu_from_edit;
static bool move_capable, moving;
static uint32_t move_id, move_index, move_origin, move_pending_index, list_focus_id;
typedef enum { MOVE_IDLE, MOVE_PREVIEW, MOVE_COMMIT } move_job_t;
static move_job_t move_job;
static uint8_t setup_confirm,look_row,look_channel,sync_pending;
static bool look_capable;
static look_t look,look_draft;
static display_t display={1,1};
static uint8_t *original_font;
static uint8_t anim_frame;
static uint8_t display_row, power_choice, power_confirm;
static bool system_capable, power_capable, system_loaded, tools_capable, custom_vision;
static char provider_label[96]="Custom";
enum {TK_WIFI,TK_SAVED_WIFI,TK_FAVORITES,TK_SEARCH,TK_GALLERY,TK_DASHBOARD,TK_PROVIDERS,TK_INSTRUCTIONS,TK_ROLLBACK,TK_STORE,TK_MY_APPS,TK_STORAGE,TK_APP_DETAIL,TK_GAME,TK_POPULAR,TK_RATED,TK_NEWEST,TK_STORAGE_SUMMARY,TK_BLUETOOTH,TK_VERIFIED,TK_UPDATES};
enum {TA_CONNECT=1,TA_FAV_GET,TA_FAV_SAVE,TA_FAV_DELETE,TA_PHOTO,TA_PROVIDER,TA_INSTRUCTIONS,TA_DASHBOARD_CLOSE,TA_APP_DETAIL,TA_APP_INSTALL,TA_APP_RUN,TA_APP_REMOVE,TA_APP_MOVE,TA_APP_SELECT,TA_APP_INPUT,TA_APP_REMOVE_DATA,TA_APP_UPDATE_ALL,TA_NATIVE_BACK,TA_APP_REFRESH};
enum {TE_NONE,TE_SEARCH,TE_FAVORITE,TE_INSTRUCTIONS,TE_THEME_NAME,TE_TERMINAL,TE_APP};
static uint8_t tool_kind,tool_selection,tool_count,tool_edit,tool_pending,tool_confirm;
static bool tool_more, gallery_preview,rollback_request;
static uint16_t tool_page;
static char tool_text[481],tool_query[101];
static struct {uint32_t id,aux; char title[41],desc[79];} tool_rows[6];
static uint8_t app_view[80],app_origin,app_installed;
static bool app_valid,app_entry;
static uint8_t app_mode;
static bool app_nested;
static bool music_active,music_poll,music_art_valid,music_art_receiving;
static clock_t music_last_poll;
static uint16_t music_art_offset;
static uint8_t music_art[MUSIC_ART_PACKED];
static uint8_t row_icons[6][64],row_icon_mask;
static char native_title[41];
static uint32_t storage_mib[5];
static uint8_t app_phase=255;
static uint32_t app_done,app_total,app_rate;
static uint32_t app_id;
static const char *const tool_names[]={"Nearby Wi-Fi","Saved Wi-Fi","Favorite prompts","Search conversations","Photo gallery","Local dashboard","AI providers","Custom instructions","Rollback update","App Store","My Apps","App Storage","App details","Game","Most downloaded","Top rated","Newest","Storage","Bluetooth","Verified apps","App updates"};

static uint32_t system_version, system_uptime;
static int16_t system_temp;
static uint16_t system_total,system_available;
static uint8_t system_cpu;
static clock_t last_system;
static bool platform_capable,standalone_camera,system_home,power_home;
static uint8_t hub_tiles[3],system_disk=255,system_signal=255;
static char system_ip[16]="--";
static term_ui_t term;
static bool term_modern;
static clock_t term_poll;

static uint8_t selected_message, menu_top, pref_row, list_select, list_count;
static uint8_t guide_topic,help_category=255,help_selection,help_top;
static bool help_from_home;
static uint16_t doc_scroll;
static uint16_t page_num, list_page;
static bool page_newer;
static uint32_t chat_id, edit_id, rename_id;
static bool edit_photo;
static char chat_title[41]="Pi84";
static struct {uint32_t id, count; char title[41];} chat_rows[6];
typedef struct {uint8_t model, effort, length; uint16_t limit;} preference_t;
static preference_t prefs={2,1,1,1024}, draft;
static const uint16_t token_steps[]={512,1024,1536,2048,3072,4096};
static const char *model_names[]={"GPT-OSS 120B","Qwen 3.8 27B","Custom"};
static const char *effort_names[]={"None","Low","Medium","High"};
static bool camera_allowed(void){return prefs.model==1||(prefs.model==2&&tools_capable&&custom_vision);}
static const char *length_names[]={"Concise","Balanced","Detailed"};
static uint32_t usage_values[6], retry_seconds, quota_values[5]={0xffffffffUL,0xffffffffUL,0xffffffffUL,0xffffffffUL,0xffffffffUL};
static uint8_t usage_flags;
static clock_t usage_time;
static bool usage_loaded;
static bool page_receiving;
static uint32_t incoming_id;
static bool incoming_user,incoming_photo;
static uint16_t incoming_len;
static char incoming_text[MSG_CAP+1];

static bool preview_started, photo_attached;
static char input[INPUT_CAP+1];
static uint16_t input_len, cursor;
static uint8_t typing_mode; // 0 lower, 1 upper, 2 numeric
static uint8_t symbol_mode;
static screen_t screen=SCREEN_HOME,menu_parent=SCREEN_SETTINGS;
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
static clock_t last_status, last_hello, last_progress, last_draw,last_update_check,last_input,auto_restart_at;
static bool auto_restart;
static srl_device_t serial_device;
static usb_device_t pending_device;
static uint8_t serial_buffer[4096], tx_buf[P_FRAME];
static uint16_t tx_len, tx_pos;
static parser_t parser;
static bool update_checked=false,launch_updater=false,prompt_capable=false;
static uint8_t update_activity;
static bool offer_select,offer_key_ready,update_probe;
static uint32_t offered_version,deferred_version;
static bool update_capable, update_flow, update_manual, update_wait_restart;
static bool update_auto_blocked, report_confirmed, update_signal_pending;
static uint8_t update_signal[113], update_signal_len;
static uint16_t update_signal_id;
static uint8_t receipt_state,receipt_slot;
static uint32_t receipt_version;
static clock_t last_report;
static uint8_t rx_buf[512];

static bool elapsed(clock_t then, unsigned long ms) {
    return (uint32_t)(clock()-then) >= (uint32_t)((ms/1000UL)*CLOCKS_PER_SEC+(ms%1000UL)*CLOCKS_PER_SEC/1000UL);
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
static uint16_t chat_width(char c){return look.font==0?6:char_width(c);}
static int chat_line_height(void){return look.font==0?10:display_line_height(display);}
static uint16_t chat_wrap(void){return (look.full?280:BUBBLE_TEXT)/display.scale;}
static void font_start(uint8_t font){
    if(font==0){original_font=gfx_SetFontData(small_font);gfx_SetMonospaceFont(6);}
    gfx_SetTextScale(font==2?2:1,font==2?2:1);
}
static void font_end(uint8_t font){
    if(font==0){gfx_SetFontData(original_font);gfx_SetMonospaceFont(0);}
    gfx_SetTextScale(1,1);
}
static void bubble(int x,int y,int w,int h,bool user,uint8_t shape){
    uint8_t c=user?COLOR_USER:COLOR_AI;
    if(shape==0)rounded(x,y,w,h,c);
    else if(shape==1)rect(x,y,w,h,c);
    else rect(user?x+w-3:x,y,3,h,COLOR_FOCUS);
}
static void measure(message_t *m) {
    uint16_t pos=0; m->lines=0; m->width=0;
    do {
        line_t l=text_line(m->body,m->len,pos,chat_wrap(),chat_width);
        if(l.width*display.scale>m->width) m->width=l.width*display.scale;
        ++m->lines; pos=l.next;
    } while(pos<m->len);
    if(m->len && m->body[m->len-1]=='\n') ++m->lines;
    m->height=m->lines*chat_line_height()+10;
}
static int content_height(void) {
    int total=8;
    for(uint8_t i=0;i<count;i++) total+=messages[i].height+display_gap(display);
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
static void apply_display(void) {
    int old_max=max_scroll(),old_scroll=scroll;
    display=(display_t){look.font==2?2:1,look.spacing};
    for(uint8_t i=0;i<count;i++) measure(&messages[i]);
    int next_max=max_scroll();
    if(!follow&&old_max>0)scroll=(int)((uint32_t)old_scroll*next_max/old_max);
    clamp_scroll();
    dirty=true;
}
static message_t *add_message(bool user,const char *text) {
    if(count==MSG_COUNT) {
        if(!follow) scroll-=messages[0].height+display_gap(display);
        memmove(messages,messages+1,(MSG_COUNT-1)*sizeof(message_t));
        count--;
    }
    message_t *m=&messages[count++];
    m->id=0;m->photo=false;m->user=user; m->len=(uint16_t)strlen(text);
    if(m->len>MSG_CAP) m->len=MSG_CAP;
    memcpy(m->body,text,m->len); m->body[m->len]=0;
    measure(m); clamp_scroll(); dirty=true;
    return m;
}
static void append_reply(const uint8_t *data,uint16_t n) {
    if(!count || messages[count-1].user) return;
    message_t *m=&messages[count-1];
    if(n>MSG_CAP-m->len) {
        if(modern&&job==JOB_CHAT) {
            uint16_t room=MSG_CAP-m->len;
            if(room) append_reply(data,room);
            add_message(false,"");
            append_reply(data+room,n-room);
            return;
        }
        n=MSG_CAP-m->len;
    }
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
    uint8_t rgb[14][3];
    const look_t *l=screen==SCREEN_THEME||screen==SCREEN_COLOR?&look_draft:&look;
    look_colors(l,l->active,rgb);
    for(uint8_t i=0;i<14;i++)p[i]=gfx_RGBTo1555(rgb[i][0],rgb[i][1],rgb[i][2]);
    if(screen==SCREEN_COLOR){const uint8_t *c=l->custom[l->active-THEME_COUNT].rgb[look_row];p[14]=gfx_RGBTo1555(c[0],c[1],c[2]);}
    for(uint8_t r=0;r<6;r++) for(uint8_t g=0;g<6;g++) for(uint8_t b=0;b<6;b++)
        p[16+36*r+6*g+b]=gfx_RGBTo1555(r*51,g*51,b*51);
    gfx_SetPalette(p,sizeof p,0);
}
static void graphics_start(void) {
    gfx_Begin();palette();gfx_SetDrawBuffer();
    gfx_SetTextTransparentColor(COLOR_TRANSPARENT);
    gfx_SetTextBGColor(COLOR_TRANSPARENT);
    gfx_SetTextConfig(gfx_text_clip);
    gfx_SetTextScale(1,1);
}
// An archive garbage collection can display a TI-OS confirmation prompt.
// Restore 16-bit OS graphics before it, then rebuild the UI afterward.
static void theme_before_gc(void){gfx_End();}
static void theme_after_gc(void){graphics_start();dirty=true;}
static void header(const char *title) {
    rect(0,0,320,CHAT_TOP,COLOR_BAR);
    const char *version="v" PI84_VERSION_STR;
    int vx=310-(int)gfx_GetStringWidth(version);
    text_at(version,vx,3,COLOR_MUTED);
    uint8_t col=ai_ready?COLOR_GOOD:(pi_seen?COLOR_WARN:COLOR_MUTED);
    line_t st=text_line(status,(uint16_t)strlen(status),0,100,char_width);
    int sx=vx-8-st.width;
    gfx_SetColor(col);gfx_FillCircle(sx-8,7,3);draw_line(status,st,sx,3,col);
    char path[110];
    const char *parent="Home";
    if(screen==SCREEN_AI_HOME)title="AI Assistant";
    else if(screen==SCREEN_SETTINGS)title="Settings";
    else if(screen==SCREEN_HOME)title="";
    else if(screen==SCREEN_HELP||screen==SCREEN_GUIDE){
        parent="Home/Help";if(screen==SCREEN_HELP)title=help_category==255?"":guide_category_title(help_category);
    } else if(screen==SCREEN_TOOLS||(screen==SCREEN_EDIT&&tool_edit==TE_APP)){
        uint8_t base=tool_kind==TK_GAME||tool_kind==TK_APP_DETAIL?app_origin:tool_kind;
        if(base==TK_MY_APPS)parent="Home/Apps";
        else if(base==TK_STORAGE||base==TK_STORAGE_SUMMARY)parent="Home/Settings/Storage";
        else if(base==TK_BLUETOOTH)parent="Home/Settings/Connections";
        else if(base>=TK_STORE)parent="Home/App Store";
        else if(base==TK_WIFI||base==TK_SAVED_WIFI)parent="Home/Settings/Connections";
        else if(base==TK_DASHBOARD||base==TK_ROLLBACK)parent="Home/Settings/Advanced";
        else parent="Home/AI Assistant";
        if(tool_kind==TK_MY_APPS||tool_kind==TK_STORE||tool_kind==TK_STORAGE_SUMMARY)title="";
        if((tool_kind==TK_GAME||tool_kind==TK_APP_DETAIL||tool_kind==TK_BLUETOOTH)&&native_title[0])title=native_title;
    } else if(screen==SCREEN_CHAT||screen==SCREEN_LIST||screen==SCREEN_TOKEN||screen==SCREEN_PREF||screen==SCREEN_USAGE||(screen==SCREEN_EDIT&&tool_edit==TE_NONE))parent="Home/AI Assistant";
    else if(screen!=SCREEN_LIVE&&screen!=SCREEN_PREVIEW&&screen!=SCREEN_POWER&&screen!=SCREEN_POWER_CONFIRM&&screen!=SCREEN_POWER_RESULT)parent=menu_parent==SCREEN_AI_HOME||menu_parent==SCREEN_CHAT?"Home/AI Assistant":"Home/Settings";
    snprintf(path,sizeof path,"%s%s%s",parent,title[0]?"/":"",title);
    if(gfx_GetStringWidth(path)>300)snprintf(path,sizeof path,"Home/.../%s",title[0]?title:parent+5);
    line_t t=text_line(path,(uint16_t)strlen(path),0,300,char_width);
    text_at("Pi84",9,3,COLOR_WHITE);draw_line(path,t,9,15,COLOR_WHITE);
}
static void draw_scrollbar(int x,int y,int height,uint32_t total,uint32_t visible,uint32_t position) {
    scrollbar_t thumb=scrollbar_geometry((uint16_t)height,total,visible,position);
    rounded(x,y,6,height,COLOR_INPUT);
    rect(x,y+thumb.offset,6,thumb.length,COLOR_FOCUS);
}
static void draw_chat(void) {
    clamp_scroll();
    gfx_SetClipRegion(0,CHAT_TOP,311,CHAT_BOTTOM);
    int y=CHAT_TOP+7-scroll;
    if(!count) {
        text_at("Start a conversation",99,79,COLOR_WHITE);
        text_at("Select message or camera.",76,96,COLOR_MUTED);
    }
    for(uint8_t i=0;i<count;i++) {
        message_t *m=&messages[i];
        int w=m->width+18; if(w<44) w=44;
        if(!m->len&&display.scale==2&&w<64)w=64;
        if(look.full)w=298;
        int x=m->user?308-w:9;
        if(y+m->height>CHAT_TOP && y<CHAT_BOTTOM) {
            bubble(x,y,w,m->height,m->user,look.shape);
            if(selecting&&selected_message==i) outline(x,y,w,m->height,COLOR_HIGHLIGHT);
            uint16_t pos=0; int ly=y+6;
            if(!m->len && !m->user && job==JOB_CHAT) {
                font_start(look.font);
                text_at(look.animation?(anim_frame==0?".":anim_frame==1?"..":"..."):"...",x+9,ly,COLOR_WHITE);
                font_end(look.font);
            } else {
                while(pos<m->len) {
                    line_t l=text_line(m->body,m->len,pos,chat_wrap(),chat_width);
                    if(ly>=CHAT_TOP && ly+8*display.scale<=CHAT_BOTTOM){
                        font_start(look.font);
                        uint8_t col=COLOR_WHITE;
                        if(!m->user&&l.start<m->len&&m->body[l.start]=='#')col=COLOR_FOCUS;
                        else if(!m->user&&l.start<m->len&&(m->body[l.start]=='`'||m->body[l.start]=='$'))col=COLOR_MUTED;
                        else if(!m->user&&l.start+1<m->len&&m->body[l.start]=='-'&&m->body[l.start+1]==' ')col=COLOR_FOCUS;
                        draw_line(m->body,l,x+9,ly,col);
                        font_end(look.font);
                    }
                    ly+=chat_line_height();pos=l.next;
                }
            }
        }
        y+=m->height+display_gap(display);
    }
    gfx_SetClipRegion(0,0,320,240);
    if(modern) {
        char h[48]; snprintf(h,sizeof h,"MODE: Menu | %s/%s",prefs.model==0?"GPT":prefs.model==1?"Qwen":"Custom",effort_names[prefs.effort]);
        header(h);
    } else header("MODE: Menu");
    // The thumb shows the position within the loaded page. Older/newer
    // page arrows remain visible even when this page fits on screen.
    int top=CHAT_TOP+3,bottom=CHAT_BOTTOM-3;
    if(modern&&page_more){gfx_SetColor(COLOR_FOCUS);gfx_FillTriangle(313,top+5,319,top+5,316,top);top+=8;}
    if(modern&&page_num>0){gfx_SetColor(COLOR_FOCUS);gfx_FillTriangle(313,bottom-5,319,bottom-5,316,bottom);bottom-=8;}
    if(look.scrollbar)draw_scrollbar(313,top,bottom-top,content_height(),CHAT_H,scroll);
    rect(0,CHAT_BOTTOM,320,30,COLOR_BAR);
    rounded(5,215,30,20,COLOR_INPUT);
    if(selection==0) outline(5,214,30,22,COLOR_HIGHLIGHT);
    camera_icon(12,218,modern&&!camera_allowed()?COLOR_MUTED:COLOR_WHITE);
    rounded(40,215,275,20,COLOR_INPUT);
    if(selection==1) outline(40,214,275,22,COLOR_HIGHLIGHT);
    const char *label=selecting?"ENTER edit  RIGHT view photo":
        job==JOB_PAGE?"Loading saved chat...":
        job==JOB_CAPTURE?"Capturing photo...":
        job==JOB_CHAT?"Receiving reply... CLEAR: stop":
        job==JOB_UPDATE?"Checking / receiving update...":
        job==JOB_OTHER?"Working...":
        notice[0]?notice:modern&&page_num>0?"Older page - DOWN for newer":selection==0&&modern&&!camera_allowed()?"Choose a vision model":photo_attached?"Photo attached - type message":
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
    if(active) outline(x,212,w,24,COLOR_HIGHLIGHT);
    text_at(s,x+(w-(int)gfx_GetStringWidth(s))/2,220,COLOR_WHITE);
}
static void wrap_at(const char *,int,int,int,uint8_t,uint8_t);
static void draw_preview(void) {
    header("Photo preview");
    // Map the portable 216-color preview palette directly into GraphX.
    preview_image.width=PW; preview_image.height=PH;
    gfx_Sprite_NoClip((gfx_sprite_t *)&preview_image,80,38);
    outline(79,37,PW+2,PH+2,COLOR_MUTED);
    if(saved_photo_view) {
        text_at("Saved photo - local preview",77,170,COLOR_MUTED);
        rect(0,CHAT_BOTTOM,320,30,COLOR_BAR);
        footer_button(5,310,"CLEAR: back to chat",true);
        return;
    }
    if(notice[0])wrap_at(notice,10,170,300,COLOR_WARN,1);
    else text_at(standalone_camera?"Local preview - select vision AI to attach":"Preview only - full image sent",standalone_camera?6:74,170,COLOR_MUTED);
    text_at("LEFT/RIGHT then ENTER",92,186,COLOR_MUTED);
    rect(0,CHAT_BOTTOM,320,30,COLOR_BAR);
    footer_button(5,100,"Retake",preview_select==0);
    footer_button(110,100,"Accept",preview_select==1);
    footer_button(215,100,"Cancel",preview_select==2);
}
static void draw_edit(void) {
    header(tool_edit==TE_APP?"App input":tool_edit==TE_THEME_NAME?"Name theme":tool_edit==TE_SEARCH?"Search conversations":tool_edit==TE_FAVORITE?"Favorite prompt":tool_edit==TE_INSTRUCTIONS?"Custom instructions":rename_id?"Rename conversation":edit_id?"Edit and resend":photo_attached?"Photo message":"New message");
    const char *shown=input;
    rounded(7,34,306,145,COLOR_AI);
    uint16_t pos=0, lines=0, caret_line=0;
    int caret_x=0;
    // Find cursor's display line and scroll editor to keep it visible.
    do {
        line_t l=text_line(shown,input_len,pos,282,char_width);
        if(cursor>=l.start && (cursor<l.next || (l.next==input_len && cursor==input_len))) {
            caret_line=lines; caret_x=0;
            for(uint16_t i=l.start;i<cursor&&i<l.end;i++) caret_x+=char_width(shown[i]);
        }
        ++lines; pos=l.next;
    } while(pos<input_len);
    uint16_t first=caret_line>10?caret_line-10:0;
    pos=0; lines=0;
    do {
        line_t l=text_line(shown,input_len,pos,282,char_width);
        if(lines>=first && lines<first+11)
            draw_line(shown,l,16,42+(lines-first)*LINE_H,COLOR_WHITE);
        lines++; pos=l.next;
    } while(pos<input_len);
    if(caret_line>=first) rect(16+caret_x,41+(caret_line-first)*LINE_H,1,10,COLOR_FOCUS);
    const char *mode=symbol_mode==2?"Symbols 2":symbol_mode?"Symbols 1":typing_mode==0?"abc":typing_mode==1?"ABC":"123";
    text_at(mode,10,186,COLOR_FOCUS);
    text_at(symbol_mode==2?"a:$ b:% c:& d:| e:\\ f:\" g:~ h:`": "ALPHA: abc/ABC/123  2nd: symbols",68,186,COLOR_MUTED);
    char size[22]; snprintf(size,sizeof size,"%u/%u",(unsigned)input_len,tool_edit==TE_THEME_NAME?12:rename_id?40:tool_edit==TE_SEARCH?100:INPUT_CAP);
    text_at(size,10,201,COLOR_MUTED);
    if(notice[0])wrap_at(notice,75,201,236,COLOR_WARN,1);else text_at("DEL: erase   CLEAR: cancel",92,201,COLOR_MUTED);
    rect(0,CHAT_BOTTOM,320,30,COLOR_BAR);
    footer_button(5,310,tool_edit?"ENTER: save / search":rename_id?"ENTER: save name":edit_id?"ENTER: resend as new branch":photo_attached?"ENTER: send photo + message":"ENTER: send message",true);
}
typedef enum {
    MENU_EXIT, MENU_INFO, MENU_SYSTEM, MENU_WIFI, MENU_SAVED, MENU_NEW, MENU_SEARCH, MENU_FAVORITES,
    MENU_GALLERY, MENU_AI, MENU_PROVIDER, MENU_INSTRUCTIONS, MENU_THEME, MENU_DISPLAY,
    MENU_GUIDE, MENU_UPDATE,MENU_LATEST, MENU_ROLLBACK,MENU_TOKEN, MENU_USAGE,
    MENU_DASHBOARD,MENU_POWER, MENU_SETUP, MENU_SSH, MENU_STORAGE, MENU_BLUETOOTH, MENU_COUNT
} menu_item_t;
static const char *const menu_items[MENU_COUNT]={
    "Exit Pi84","Connection information","Pi system information","Wi-Fi manager","Saved conversations","New conversation",
    "Search conversations","Favorite prompts","Image gallery","AI settings","AI providers","Custom instructions",
    "Themes","Display settings","User guide","Check for update","Latest update","Rollback update",
    "Token limit","Token / rate usage","Local dashboard","Pi power menu","Start Wi-Fi / API setup","SSH terminal","Storage","Bluetooth"
};
typedef enum { G_WIFI,G_LOOK,G_UPDATE,G_ADVANCED,G_HELP,G_CONNECT,G_TOOLS,G_AI,G_CHAT,G_EDIT,G_DIRECT } menu_group_t;
static const uint8_t groups[][10]={
    {MENU_WIFI,MENU_SETUP,MENU_BLUETOOTH,MENU_INFO,255},
    {MENU_THEME,MENU_DISPLAY,255},
    {MENU_UPDATE,MENU_LATEST,255},
    {MENU_SSH,MENU_DASHBOARD,MENU_ROLLBACK,255},
    {MENU_STORAGE,255},
    {MENU_SYSTEM,255},
    {MENU_SEARCH,MENU_FAVORITES,MENU_GALLERY,255},
    {MENU_AI,MENU_PROVIDER,MENU_INSTRUCTIONS,MENU_TOKEN,255},
    {MENU_AI,MENU_PROVIDER,MENU_TOKEN,MENU_USAGE,MENU_FAVORITES,MENU_THEME,MENU_DISPLAY,MENU_SETUP,MENU_UPDATE,255},
    {MENU_AI,MENU_TOKEN,MENU_USAGE,MENU_FAVORITES,MENU_THEME,MENU_DISPLAY,MENU_GUIDE,MENU_LATEST,255},
};
static const char *const group_titles[]={"Internet & Wi-Fi","Appearance","Software update","Advanced","Storage","Device info","Chat tools","AI settings","Chat options","Draft options"};
static uint8_t menu_group=G_WIFI;
static uint8_t menu_count(void){if(menu_group==G_DIRECT)return 0;uint8_t n=0;while(groups[menu_group][n]!=255)n++;return n;}
static void open_group(uint8_t g,screen_t parent){
    menu_group=g;menu_parent=parent;menu_select=menu_top=0;screen=SCREEN_MENU;notice[0]=0;
}
static screen_t menu_leaf_back(void){return menu_group==G_DIRECT?menu_parent:SCREEN_MENU;}
#define MENU_VISIBLE 6
static bool menu_available(uint8_t i) {
    if(menu_from_edit&&i!=MENU_AI&&i!=MENU_THEME&&i!=MENU_DISPLAY&&i!=MENU_GUIDE&&i!=MENU_LATEST&&i!=MENU_TOKEN&&i!=MENU_USAGE&&i!=MENU_FAVORITES)return false;
    if(!modern&&(i==MENU_AI||i==MENU_SAVED||i==MENU_TOKEN||i==MENU_USAGE))return false;
    if(i==MENU_SYSTEM&&!system_capable)return false;
    if(i==MENU_SSH&&(!pi_seen||!platform_capable||photo_attached))return false;
    if(i==MENU_WIFI||i==MENU_SEARCH||i==MENU_FAVORITES||i==MENU_GALLERY||i==MENU_PROVIDER||i==MENU_INSTRUCTIONS||i==MENU_DASHBOARD||i==MENU_ROLLBACK||i==MENU_STORAGE||i==MENU_BLUETOOTH)
        if(!tools_capable||photo_attached)return false;
    if(i==MENU_POWER&&(!power_capable||photo_attached))return false;
    return true;
}
static void draw_menu(void) {
    if(menu_group==G_DIRECT){screen=SCREEN_AI_HOME;return;}
    header(group_titles[menu_group]);
    uint8_t total=menu_count();
    if(menu_select<menu_top)menu_top=menu_select;
    if(menu_select>=menu_top+MENU_VISIBLE)menu_top=menu_select-(MENU_VISIBLE-1);
    for(uint8_t j=0;j<MENU_VISIBLE&&menu_top+j<total;j++) {
        uint8_t i=groups[menu_group][menu_top+j];
        int y=32+j*28;rounded(10,y,291,25,COLOR_AI);
        if(menu_select==menu_top+j)outline(10,y,291,25,COLOR_HIGHLIGHT);
        text_at(i==MENU_FAVORITES&&menu_from_edit?"Save draft as favorite":menu_items[i],21,y+9,menu_available(i)?COLOR_WHITE:COLOR_MUTED);
    }
    draw_scrollbar(309,32,165,total,MENU_VISIBLE,menu_top);
    if(notice[0])wrap_at(notice,12,203,296,COLOR_WARN,1);
    text_at("UP/DOWN  ENTER  CLEAR: back",12,224,COLOR_MUTED);
    char page[14];snprintf(page,sizeof page,"%u/%u",(unsigned)menu_select+1,(unsigned)total);
    text_at(page,308-(int)gfx_GetStringWidth(page),224,COLOR_MUTED);
}
static void draw_setup_confirm(void) {
    header("Wi-Fi / API setup");
    rounded(8,43,304,150,COLOR_AI);
    text_at("Start setup?",18,56,COLOR_WHITE);
    wrap_at("Are you sure? The Pi will disconnect from its current Wi-Fi and activate its setup hotspot.",18,76,282,COLOR_WARN,5);
    wrap_at("Your saved conversations will not be deleted.",18,132,282,COLOR_WHITE,3);
    if(notice[0])wrap_at(notice,16,198,288,COLOR_WARN,1);
    footer_button(9,147,"Cancel",setup_confirm==0);
    footer_button(164,147,"Start setup",setup_confirm==1);
}
static const char *const color_names[]={"Background","My bubble","AI bubble","Text","Accent","Top bar","Selection"};
static void look_preview(const look_t *l,int y){
    int h=(l->font==2?20:l->font==0?10:12)+8;
    int w=l->full?290:125,gap=display_gap((display_t){1,l->spacing});
    rect(8,y,304,76,COLOR_BG);
    bubble(14,y+2,w,h,false,l->shape);
    y+=h+gap+2;bubble(306-w,y,w,h,true,l->shape);
    font_start(l->font);
    text_at("Hello!",22,y-h-gap+4,COLOR_WHITE);
    text_at("Hi!",314-w,y+4,COLOR_WHITE);
    font_end(l->font);
    if(l->scrollbar)draw_scrollbar(312,y-h-gap+2,h*2+gap,180,80,0);
}
static void draw_theme(void){
    header("Themes");
    text_at("<",14,37,COLOR_FOCUS);text_at(">",298,37,COLOR_FOCUS);
    const char *name=look_name(&look_draft,look_draft.active);
    text_at(name,160-(int)gfx_GetStringWidth(name)/2,37,COLOR_WHITE);
    look_preview(&look_draft,59);
    text_at("LEFT/RIGHT: preview   ENTER: save",10,140,COLOR_MUTED);
    text_at("2nd: customize   ALPHA: rename",10,155,COLOR_MUTED);
    text_at("DEL: remove custom theme",10,170,COLOR_MUTED);
    text_at("+: send to Pi   -: load from Pi",10,185,COLOR_MUTED);
    if(notice[0])wrap_at(notice,10,201,300,COLOR_WARN,2);
    else text_at("CLEAR: cancel/back",10,225,COLOR_MUTED);
}
static void draw_color(void){
    header("Customize theme");
    const custom_t *c=&look_draft.custom[look_draft.active-THEME_COUNT];
    for(uint8_t i=0;i<7;i++){
        int y=30+i*16;
        if(look_row==i)outline(8,y-2,304,15,COLOR_HIGHLIGHT);
        if(look_row==i)text_at(">",12,y,COLOR_WHITE);
        text_at(color_names[i],24,y,COLOR_WHITE);
        char b[12];snprintf(b,sizeof b,"#%02X%02X%02X",c->rgb[i][0],c->rgb[i][1],c->rgb[i][2]);
        text_at(b,175,y,COLOR_WHITE);
        if(i==look_row){rect(268,y,35,11,COLOR_SWATCH);rect(182+look_channel*16,y+10,14,2,COLOR_HIGHLIGHT);}
    }
    look_preview(&look_draft,143);
    text_at("2nd: R/G/B  LEFT/RIGHT  ENTER save",8,220,COLOR_MUTED);
    if(notice[0])text_at(notice,8,232,COLOR_WARN);
    else text_at("CLEAR: cancel",8,232,COLOR_MUTED);
}
static void draw_display(void){
    header("Display settings");
    static const char *const names[]={"Font size","Bubble spacing","Bubble shape","Message layout","Chat scrollbar","Animations"};
    static const char *const values[][3]={{"Small","Normal","Large"},{"Compact","Normal","Spacious"},{"Rounded","Square","Minimal"},{"Left/right","Full width"},{"Hidden","Visible"},{"Off","On"}};
    const uint8_t *v=(const uint8_t*)&look_draft+1;
    for(uint8_t i=0;i<6;i++){
        int y=30+i*19;
        if(display_row==i)outline(8,y-2,304,17,COLOR_HIGHLIGHT);
        text_at(names[i],13,y+2,COLOR_MUTED);
        const char *val=values[i][v[i]];text_at(val,300-(int)gfx_GetStringWidth(val),y+2,COLOR_WHITE);
    }
    look_preview(&look_draft,145);
    if(notice[0])text_at(notice,10,222,COLOR_WARN);
    else text_at("ENTER save  2nd reset  CLEAR back",10,223,COLOR_MUTED);
}
static bool commit_look(void){
    ti_SetGCBehavior(theme_before_gc,theme_after_gc);
    bool saved=look_save(&look_draft);
    ti_SetGCBehavior(NULL,NULL);
    if(saved){look=look_draft;apply_display();palette();}
    note(saved?"Appearance saved":"Cannot save appearance");
    return saved;
}
static void draw_system(void) {
    header("Live system monitor");
    if(!system_loaded)text_at(job==JOB_SYSTEM?"Reading system...":"No telemetry yet",12,42,COLOR_MUTED);
    else {
        char b[70];snprintf(b,sizeof b,"Pi v%u.%u.%u / Calc v%s",(unsigned)(system_version>>16),(unsigned)((system_version>>8)&255),(unsigned)(system_version&255),PI84_VERSION_STR);
        text_at(b,12,34,COLOR_FOCUS);
        snprintf(b,sizeof b,"Local IP: %s",system_ip);text_at(b,12,48,COLOR_WHITE);
        for(uint8_t i=0;i<3;i++){
            int y=65+36*i;unsigned v=255;
            const char *label=i==0?"CPU":i==1?"RAM":"Root disk";
            if(i==0)v=system_cpu;
            else if(i==1&&system_total&&system_available<=system_total)v=(unsigned)(100UL*(system_total-system_available)/system_total);
            else if(i==2)v=system_disk;
            rounded(8,y,304,32,COLOR_AI);text_at(label,15,y+5,COLOR_MUTED);
            if(v<=100){if(i==1)snprintf(b,sizeof b,"%u/%u MiB (%u%%)",system_total-system_available,system_total,v);else snprintf(b,sizeof b,"%u%%",v);rect(15,y+20,290,5,COLOR_INPUT);rect(15,y+20,290*v/100,5,COLOR_FOCUS);}
            else strcpy(b,"N/A");
            text_at(b,300-(int)gfx_GetStringWidth(b),y+5,COLOR_WHITE);
        }
        if(system_temp==(int16_t)-32768)strcpy(b,"Temp: N/A");
        else {int t=system_temp<0?-system_temp:system_temp;snprintf(b,sizeof b,"Temp: %s%d.%d C",system_temp<0?"-":"",t/10,t%10);}
        text_at(b,12,176,COLOR_WHITE);
        if(system_signal<=100){snprintf(b,sizeof b,"Wi-Fi: ~%u%%",system_signal);text_at(b,190,176,COLOR_WHITE);}
        if(system_uptime!=0xffffffffUL){snprintf(b,sizeof b,"Uptime: %luh %lum",(unsigned long)(system_uptime/3600UL),(unsigned long)(system_uptime/60UL%60));text_at(b,12,190,COLOR_WHITE);}
    }
    if(notice[0])wrap_at(notice,12,203,296,COLOR_WARN,1);
    else if(!pi_seen)text_at("Disconnected - stale values",12,203,COLOR_WARN);
    text_at("ENTER refresh   CLEAR back",45,225,COLOR_MUTED);
}
static void draw_power(void) {
    header("Pi power menu");
    const char *items[]={"Restart Raspberry Pi","Shut down Raspberry Pi","Back"};
    for(uint8_t i=0;i<3;i++){
        int y=44+i*40;rounded(8,y,304,34,COLOR_AI);
        if(power_choice==i)outline(8,y,304,34,COLOR_HIGHLIGHT);
        text_at(items[i],18,y+13,COLOR_WHITE);
    }
    wrap_at("Shut down before using a power switch. Never cut power during an update.",14,171,292,COLOR_WARN,3);
    text_at("UP/DOWN  ENTER  CLEAR back",17,224,COLOR_MUTED);
}
static void draw_power_confirm(void) {
    header("Confirm Pi power action");
    rounded(8,43,304,150,COLOR_AI);
    text_at(power_choice?"Shut down the Pi?":"Restart the Pi?",18,56,COLOR_WHITE);
    wrap_at(power_choice?"Linux will halt and disconnect. Wait for complete shutdown before switching off. Cutting power early can corrupt the SD card.":
            "This will restart Linux. Wi-Fi and USB will disconnect temporarily. The calculator can reconnect after boot.",
            18,78,282,COLOR_WARN,6);
    if(job==JOB_POWER)text_at("Sending power request...",18,164,COLOR_MUTED);
    else if(notice[0])wrap_at(notice,18,151,282,COLOR_WARN,3);
    footer_button(9,147,"Cancel",power_confirm==0);
    footer_button(164,147,power_choice?"Shut down":"Restart",power_confirm==1);
}
static void draw_power_result(void) {
    header(power_choice?"Shutdown requested":"Restart requested");
    rounded(8,47,304,133,COLOR_AI);
    wrap_at(power_choice?"Shutdown requested, NOT complete yet. Keep power connected until Linux has halted and SD activity has stopped. A disconnected USB link alone is not proof.":
            "Linux accepted the restart request. It may take a minute or more for the Pi to boot and reconnect. Return to chat when ready.",
            18,62,282,COLOR_WHITE,8);
    footer_button(5,310,"CLEAR / ENTER: home",true);
}
static void wrap_at(const char *text,int x,int y,int width,uint8_t col,uint8_t lines) {
    uint16_t pos=0,len=(uint16_t)strlen(text);
    while(pos<len&&lines--) {
        line_t line=text_line(text,len,pos,width,char_width);
        draw_line(text,line,x,y,col);
        pos=line.next;y+=11;
    }
}
static const char *document_body(void) {
    return screen==SCREEN_GUIDE?guide_body(guide_topic):PI84_RELEASE_CHANGES;
}
static void draw_help(void){
    header("Help");
    uint8_t total=help_category==255?guide_category_count():guide_category_size(help_category);
    if(help_selection<help_top)help_top=help_selection;
    if(help_selection>=help_top+6)help_top=help_selection-5;
    for(uint8_t j=0;j<6&&help_top+j<total;j++){
        uint8_t i=help_top+j;
        int y=32+j*28;rounded(9,y,292,25,COLOR_AI);
        if(i==help_selection)outline(9,y,292,25,COLOR_HIGHLIGHT);
        rect(17,y+8,9,9,COLOR_FOCUS);
        text_at(help_category==255?guide_category_title(i):guide_title(guide_category_topic(help_category,i)),34,y+9,COLOR_WHITE);
    }
    draw_scrollbar(309,32,165,total,6,help_top);
    text_at("UP/DOWN select | ENTER open | CLEAR back",8,224,COLOR_MUTED);
}
static void draw_document(void) {
    bool guide=screen==SCREEN_GUIDE;
    const char *body=document_body();
    uint16_t max=document_max_scroll(body,char_width);
    if(doc_scroll>max)doc_scroll=max;
    header(guide?guide_title(guide_topic):"Latest update");
    if(guide){
        text_at(guide_title(guide_topic),12,37,COLOR_FOCUS);
        char page[14];snprintf(page,sizeof page,"%u/%u",(unsigned)guide_topic+1,(unsigned)guide_count());
        text_at(page,308-(int)gfx_GetStringWidth(page),37,COLOR_MUTED);
        text_at("UP/DOWN: scroll | CLEAR: topics",12,51,COLOR_MUTED);
    }else{
        text_at("Pi84 v" PI84_VERSION_STR "  |  " PI84_RELEASE_DATE,12,37,COLOR_FOCUS);
        text_at("Changes since v" PI84_PREVIOUS_VERSION,12,51,COLOR_MUTED);
    }
    rounded(6,65,308,145,COLOR_AI);
    uint16_t pos=0,len=(uint16_t)strlen(body),line_num=0;
    while(pos<len&&line_num<doc_scroll+DOCUMENT_LINES){
        line_t l=text_line(body,len,pos,DOCUMENT_WIDTH,char_width);
        if(l.next<=pos)break;
        if(line_num>=doc_scroll)draw_line(body,l,12,72+(line_num-doc_scroll)*11,COLOR_WHITE);
        line_num++;pos=l.next;
    }
    if(max){
        rect(307,69,3,136,COLOR_INPUT);
        uint16_t thumb=(uint16_t)(136UL*DOCUMENT_LINES/(max+DOCUMENT_LINES));
        rect(307,69+(int)((uint32_t)(136-thumb)*doc_scroll/max),3,thumb,COLOR_FOCUS);
    }
    text_at(max?"UP/DOWN: scroll   CLEAR: back":"CLEAR: back",12,225,COLOR_MUTED);
}
static void draw_pref(void) {
    header("AI settings");
    const char *labels[]={"Model","Reasoning effort","Response length","Max generated tokens"};
    const char *values[]={model_names[draft.model],draft.model==2?"Provider default":effort_names[draft.effort],length_names[draft.length],NULL};
    char value[16];snprintf(value,sizeof value,"%u",(unsigned)draft.limit);values[3]=value;
    for(uint8_t i=0;i<4;i++) {
        int y=31+i*27;
        rounded(8,y,304,24,COLOR_AI);
        if(pref_row==i)outline(8,y,304,24,COLOR_HIGHLIGHT);
        text_at(labels[i],16,y+8,COLOR_MUTED);
        text_at(values[i],300-(int)gfx_GetStringWidth(values[i]),y+8,COLOR_WHITE);
    }
    uint8_t idx=0;
    for(uint8_t j=0;j<6;j++)if(token_steps[j]==draft.limit)idx=j;
    if(pref_row==1||pref_row==3) {
        uint8_t a=pref_row==1?draft.effort:idx,b=pref_row==1?3:5;
        rect(16,145,288,4,COLOR_INPUT);
        rect(16,145,(288*a)/b,4,COLOR_FOCUS);
        for(uint8_t j=0;j<=b;j++)rect(16+(286*j)/b,143,2,8,COLOR_MUTED);
    }
    const char *description="";
    if(pref_row==0)description=draft.model==0?"GPT-OSS is text only. Camera disabled. Qwen supports text and images.":
        draft.model==1?"Qwen supports photos, live preview and text. Images cost extra input tokens.":provider_label;
    if(pref_row==1)description=draft.model==2?"Custom provider uses its own default reasoning behavior.":draft.effort==0?"No reasoning. Fastest replies, best for simple questions.":
        draft.effort==1?"Low: quick results; fewer reasoning tokens, saves free plan usage.":
        draft.effort==2?"Medium: balances speed, depth and token usage.":
        "High: more thorough reasoning, more tokens; may hit rate limits faster.";
    if(pref_row==2)description="Answer length is separate from reasoning effort. Token cap still applies.";
    if(pref_row==3)description=draft.limit>2048?"High usage! 1 token ~4 chars / 0.75 words. Reasoning shares this cap; free plan 8K/min.":
        "1 token ~4 English chars or 0.75 words. Input/history count separately; reasoning shares this cap.";
    wrap_at(description,13,157,294,draft.limit>2048&&pref_row==3?COLOR_WARN:COLOR_WHITE,4);
    if(notice[0])wrap_at(notice,13,201,294,COLOR_WARN,1);
    else if(pref_row==3){char approx[42];snprintf(approx,sizeof approx,"~%u words if all visible output",(unsigned)(draft.limit*3/4));text_at(approx,13,201,COLOR_MUTED);}
    text_at("LEFT/RIGHT  ENTER save  2nd reset",38,220,COLOR_MUTED);
    text_at("CLEAR back",128,232,COLOR_MUTED);
}
static void draw_token(void) {
    header("Token limit");
    text_at("Maximum generated tokens per request",13,36,COLOR_MUTED);
    char value[32];snprintf(value,sizeof value,"%u tokens",(unsigned)draft.limit);
    gfx_SetTextScale(2,2);text_at(value,16,56,COLOR_FOCUS);gfx_SetTextScale(1,1);
    uint8_t i=0;
    for(uint8_t j=0;j<6;j++)if(token_steps[j]==draft.limit)i=j;
    rect(18,88,284,5,COLOR_INPUT);rect(18,88,284*i/5,5,COLOR_FOCUS);
    for(uint8_t j=0;j<6;j++)rect(18+282*j/5,86,2,9,COLOR_MUTED);
    text_at("512",18,100,COLOR_MUTED);text_at("4096",270,100,COLOR_MUTED);
    snprintf(value,sizeof value,"~%u English words max",(unsigned)(draft.limit*3/4));text_at(value,14,119,COLOR_WHITE);
    wrap_at("1 token ~4 characters or 0.75 words. Thinking may share the limit. Input/history/images count separately.",14,135,292,COLOR_WHITE,4);
    wrap_at(draft.limit>2048?"High usage: may reach free plan rate limits quickly.":draft.limit<=1024?"Recommended for quick free-plan use.":"Balanced: more space for answers.",14,182,292,draft.limit>2048?COLOR_WARN:COLOR_GOOD,2);
    if(notice[0])wrap_at(notice,14,207,292,COLOR_WARN,1);
    text_at("LEFT/RIGHT  ENTER save  CLEAR back",20,224,COLOR_MUTED);
}
static void draw_list(void) {
    header(moving?"Move conversation":"Saved conversations");
    rounded(8,30,304,22,COLOR_AI);
    if(list_select==0&&!moving)outline(8,30,304,22,COLOR_HIGHLIGHT);
    text_at("+ New conversation",16,37,moving?COLOR_MUTED:COLOR_FOCUS);
    for(uint8_t i=0;i<list_count;i++) {
        int y=55+i*25;
        bool lifted=moving&&chat_rows[i].id==move_id;
        if(lifted) {
            rounded(10,y+3,304,23,COLOR_SHADOW);
            rounded(6,y-1,304,23,COLOR_LIFTED);
            outline(6,y-1,304,23,COLOR_HIGHLIGHT);
        } else {
            rounded(8,y,304,23,COLOR_AI);
            if(list_select==i+1&&!moving)outline(8,y,304,23,COLOR_HIGHLIGHT);
        }
        char title[41];uint8_t n=0;unsigned w=0;
        while(n<40&&chat_rows[i].title[n]&&w+char_width(chat_rows[i].title[n])<220){w+=char_width(chat_rows[i].title[n]);title[n]=chat_rows[i].title[n];n++;}
        title[n]=0;text_at(title,16,y+7,COLOR_WHITE);
        if(lifted){
            // Bright up/down markers, never over the title or message count.
            gfx_SetColor(COLOR_FOCUS);
            if(move_index>0)gfx_FillTriangle(287,y+6,299,y+6,293,y+1);
            if(list_select<list_count||list_more)gfx_FillTriangle(287,y+13,299,y+13,293,y+18);
        }else {
            char cnt[24];snprintf(cnt,sizeof cnt,"%lu",(unsigned long)chat_rows[i].count);
            text_at(cnt,300-(int)gfx_GetStringWidth(cnt),y+7,COLOR_MUTED);
        }
    }
    if(confirm_delete) {
        rect(6,193,308,45,COLOR_BAR);
        text_at("Delete selected conversation?",24,201,COLOR_WARN);
        text_at("ENTER confirm   CLEAR cancel",25,219,COLOR_WHITE);
    } else {
        char page[35];snprintf(page,sizeof page,"Page %u %s",(unsigned)list_page+1,list_more?">":"");
        if(notice[0])wrap_at(notice,10,208,300,COLOR_WARN,1);
        else text_at(job==JOB_LIST?"Loading conversations...":page,10,208,COLOR_MUTED);
        if(moving){
            text_at("UP/DOWN: move across pages",12,221,COLOR_FOCUS);
            text_at("2nd: confirm   CLEAR: cancel",12,232,COLOR_MUTED);
        }else{
            text_at("ENTER open  ALPHA rename  DEL delete",12,221,COLOR_MUTED);
            text_at(move_capable?"2nd move  LEFT/RIGHT page  CLEAR back":"LEFT/RIGHT page   CLEAR back",12,232,COLOR_MUTED);
        }
    }
}
static uint32_t retry_left(void) {
    uint32_t seconds=(uint32_t)(clock()-usage_time)/CLOCKS_PER_SEC;
    return retry_seconds>seconds?retry_seconds-seconds:0;
}
static void draw_usage(void) {
    header("API usage");
    if(!usage_loaded)text_at("Waiting for usage data...",15,41,COLOR_MUTED);
    else {
        const char *labels[]={"Requests / minute","Tokens / minute","Requests / 24 hours","Tokens / 24 hours"};
        
        char line[60];
        text_at("Local rolling usage (not account quota)",12,31,COLOR_MUTED);
        for(uint8_t i=0;i<4;i++){
            int y=45+i*24;
            text_at(labels[i],12,y,COLOR_WHITE);
            snprintf(line,sizeof line,"%lu",(unsigned long)usage_values[i]);
            text_at(line,307-(int)gfx_GetStringWidth(line),y,COLOR_MUTED);
            rect(12,y+15,296,1,COLOR_INPUT);
        }
        snprintf(line,sizeof line,"Last: %lu in + %lu out %s",(unsigned long)usage_values[4],(unsigned long)usage_values[5],usage_flags&1?"":"~");
        text_at(line,12,143,COLOR_WHITE);
        text_at(usage_flags&2?"Reported totals (local device only)":"~ Estimated tokens; local device only",12,155,COLOR_MUTED);
        if(quota_values[4]!=0xffffffffUL){
            if(quota_values[0]!=0xffffffffUL){snprintf(line,sizeof line,"Last provider: %lu requests left",(unsigned long)quota_values[0]);text_at(line,12,168,COLOR_FOCUS);}
            if(quota_values[2]!=0xffffffffUL){snprintf(line,sizeof line,"%lu tokens left (snapshot)",(unsigned long)quota_values[2]);text_at(line,12,181,COLOR_FOCUS);}
        }else text_at("Provider quota not reported.",12,181,COLOR_MUTED);
        if(retry_left()){snprintf(line,sizeof line,"Rate limit: retry in %lus",(unsigned long)retry_left());text_at(line,12,196,COLOR_WARN);}
        else text_at("Actual account limits may differ.",12,196,COLOR_MUTED);
    }
    text_at("ENTER refresh    CLEAR back",60,224,COLOR_MUTED);
}
static void draw_live(void) {
    uint8_t scale=preview_image.width==PW?1:2;
    if(live_valid&&live_zoom) {
        gfx_ScaledSprite_NoClip((gfx_sprite_t*)&preview_image,0,0,scale*2,scale*2);
        rect(0,0,320,15,COLOR_BAR);
        text_at(camera_capable?(live_fast?"LIVE Speed | 2nd quality":"LIVE Detail | 2nd quality"):"LIVE LEFT/RIGHT fit/fill",6,4,COLOR_WHITE);
        if(camera_capable&&live_magnify)text_at("2x",288,4,COLOR_FOCUS);
        rect(0,222,320,18,COLOR_BAR);text_at(live_shutter?"Capturing...":"ENTER photo  CLEAR close",9,227,COLOR_WHITE);
        return;
    }
    header("Live viewfinder");
    if(live_valid) {
        gfx_ScaledSprite_NoClip((gfx_sprite_t*)&preview_image,80,38,scale,scale);
        outline(79,37,PW+2,PH+2,COLOR_MUTED);
    } else text_at("Starting camera...",101,94,COLOR_MUTED);
    text_at("ENTER: full photo  L/R: fit/fill",9,166,COLOR_WHITE);
    if(camera_capable){
        text_at(live_fast?"2nd: Speed (80x60)":"2nd: Detail (160x120)",10,183,COLOR_FOCUS);
        text_at(live_magnify?"UP/DOWN: Zoom 2x":"UP/DOWN: Zoom 1x",10,199,COLOR_MUTED);
    }
    text_at(live_shutter?"Capturing...":"CLEAR: close",10,222,COLOR_MUTED);
}
static void power_warning(int y){
    rect(0,y,320,28,COLOR_BAR);outline(1,y+1,318,26,COLOR_WARN);
    const char *a="DO NOT POWER OFF",*b="Power loss may corrupt the Pi SD card.";
    text_at(a,160-(int)gfx_GetStringWidth(a)/2,y+4,COLOR_WARN);
    text_at(b,160-(int)gfx_GetStringWidth(b)/2,y+16,COLOR_WHITE);
}
static void draw_update_offer(void){
    char line[48];
    rounded(23,58,280,132,COLOR_SHADOW);
    rounded(20,54,280,132,COLOR_BAR);
    outline(20,54,280,132,COLOR_HIGHLIGHT);
    const char *title="New update available";
    text_at(title,160-(int)gfx_GetStringWidth(title)/2,65,COLOR_WHITE);
    snprintf(line,sizeof line,"v%s  ->  v%u.%u.%u",PI84_VERSION_STR,
             (unsigned)(offered_version>>16),(unsigned)((offered_version>>8)&255),
             (unsigned)(offered_version&255));
    text_at(line,160-(int)gfx_GetStringWidth(line)/2,82,COLOR_FOCUS);
    text_at("DO NOT POWER OFF DURING UPDATE",33,99,COLOR_WARN);
    wrap_at("Power loss may corrupt the Pi SD card.",32,112,256,COLOR_WHITE,2);
    rounded(32,139,120,24,offer_select?COLOR_AI:COLOR_FOCUS);
    rounded(168,139,120,24,offer_select?COLOR_FOCUS:COLOR_AI);
    outline(offer_select?168:32,139,120,24,COLOR_WHITE);
    text_at("Dismiss",92-(int)gfx_GetStringWidth("Dismiss")/2,147,offer_select?COLOR_WHITE:COLOR_BG);
    text_at("Update",228-(int)gfx_GetStringWidth("Update")/2,147,offer_select?COLOR_BG:COLOR_WHITE);
    const char *hint="LEFT / RIGHT   ENTER select";
    text_at(hint,160-(int)gfx_GetStringWidth(hint)/2,173,COLOR_MUTED);
}
static void draw_update(void) {
    header("Pi84 software update");
    char line[64];
    snprintf(line,sizeof line,"Calculator: v%s / slot %c",PI84_VERSION_STR,'A'+PI84_SLOT);
    text_at(line,12,38,COLOR_MUTED);
    if(job==JOB_UPDATE||update_wait_restart||update_activity)power_warning(61);
    wrap_at(notice[0]?notice:"Checking for updates...",12,117,296,COLOR_WHITE,6);
    if(update_wait_restart)text_at("Waiting for Pi to come back online",12,190,COLOR_MUTED);
    else if(job==JOB_UPDATE)text_at("Keep power and USB connected",12,190,COLOR_MUTED);
    text_at(job==JOB_UPDATE?"CLEAR: cancel":update_wait_restart?"CLEAR: return to chat":"ENTER or CLEAR: back",12,223,COLOR_MUTED);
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
    } else text_at("Settings > Wi-Fi & Internet to set up.",12,120,COLOR_MUTED);
    text_at("Calculator v" PI84_VERSION_STR,12,207,COLOR_MUTED);
    text_at("CLEAR: back",118,224,COLOR_MUTED);
}
static bool app_loading(void){
    return job==JOB_TOOL&&tool_kind>=TK_STORE&&tool_kind!=TK_MY_APPS&&tool_pending!=TA_NATIVE_BACK&&tool_pending!=TA_APP_MOVE&&tool_pending!=TA_APP_RUN&&tool_pending!=TA_APP_SELECT&&tool_pending!=TA_APP_INPUT&&tool_pending!=TA_APP_REFRESH;
}
static void draw_app_loading(void){
    static const char *const stages[]={"Connecting to store","Receiving catalog","Verifying catalog","Installing local package","Connecting for package","Downloading package","Verifying hash and signature","Saving to SD card","Complete","Removing app","Calculating storage","Using cached catalog"};
    char line[60];uint8_t phase=app_phase;
    header(tool_pending==TA_APP_INSTALL?"Installing app":tool_pending==TA_APP_REMOVE?"Uninstalling app":"Pi84 App Store");
    rounded(13,53,294,120,COLOR_AI);
    text_at(phase<12?stages[phase]:"Loading...",24,77,COLOR_WHITE);
    rect(24,101,272,14,COLOR_BAR);
    bool known=(phase==1||phase==5)&&app_total;
    if(known||phase==8){
        uint32_t percent=phase==8?100:app_done*100UL/app_total;
        if(phase!=8&&app_done==app_total)percent=100;
        if(percent>100)percent=100;
        rect(24,101,(int)(percent*272/100),14,COLOR_FOCUS);
        snprintf(line,sizeof line,"%lu%%  |  %lu / %lu B",(unsigned long)percent,(unsigned long)app_done,(unsigned long)app_total);
        text_at(phase==8?"Finished":line,24,124,COLOR_WHITE);
    }else{
        int x=(int)((clock()/((CLOCKS_PER_SEC/10)?(CLOCKS_PER_SEC/10):1))%217);
        rect(24+x,101,55,14,COLOR_FOCUS);
        if(phase==1||phase==5){snprintf(line,sizeof line,"%lu B received",(unsigned long)app_done);text_at(line,24,124,COLOR_WHITE);}
        else text_at("Please wait...",24,124,COLOR_MUTED);
    }
    if((phase==1||phase==5)&&app_rate){
        snprintf(line,sizeof line,"%lu B/s",(unsigned long)app_rate);text_at(line,24,142,COLOR_MUTED);
    }
    text_at("Keep Pi and USB connected",24,204,COLOR_MUTED);
}
static void draw_tools(void){
    if(app_loading()){draw_app_loading();return;}
    header(tool_kind==TK_GAME&&(app_mode==2||app_mode==4)?(native_title[0]?native_title:"App"):tool_names[tool_kind]);
    if(tool_kind==TK_STORAGE_SUMMARY){
        static const uint8_t colors[]={COLOR_WARN,COLOR_FOCUS,COLOR_GOOD,COLOR_BAR};
        static const char *const names[]={"System / other","App packages","App data","Available"};
        char line[48];uint32_t total=storage_mib[0];int x=12;
        snprintf(line,sizeof line,"%lu MiB total",(unsigned long)total);text_at(line,12,37,COLOR_WHITE);
        for(uint8_t i=0;i<4;i++){
            int w=total?(int)(storage_mib[i+1]/(total/296UL+1)):0;
            if(w>308-x)w=308-x;
            if(w>0)rect(x,58,w,18,colors[i]);x+=w;
            rect(12,91+i*22,10,10,colors[i]);
            snprintf(line,sizeof line,"%s: %lu MiB",names[i],(unsigned long)storage_mib[i+1]);text_at(line,30,91+i*22,COLOR_WHITE);
        }
        text_at("500 MB reserved for Linux and updates",12,185,COLOR_MUTED);
        text_at("ENTER: manage apps | CLEAR: back",12,224,COLOR_MUTED);
    }else if((tool_kind==TK_GAME||tool_kind==TK_BLUETOOTH)&&(app_mode==2||app_mode==4)){
        if(music_active&&music_art_valid){
            uint8_t scanline[MUSIC_ART_SIDE+2]={MUSIC_ART_SIDE,1};
            for(uint8_t y=0;y<MUSIC_ART_SIDE;y++){
                for(uint8_t x=0;x<MUSIC_ART_SIDE;x++)scanline[x+2]=music_art_get(music_art,(uint16_t)y*MUSIC_ART_SIDE+x);
                gfx_Sprite_NoClip((gfx_sprite_t*)scanline,10,37+y);
            }
            wrap_at(tool_text,82,32,226,COLOR_WHITE,7);
        }else wrap_at(tool_text,10,32,300,COLOR_WHITE,7);
        if(app_entry)text_at("ENTER: type input",12,196,COLOR_FOCUS);
        else for(uint8_t i=0;i<tool_count;i++){
            int y=124+i*16;
            if(i==tool_selection)rect(8,y,304,15,COLOR_BAR);
            text_at(tool_rows[i].title,14,y+3,i==tool_selection?COLOR_FOCUS:COLOR_WHITE);
        }
        text_at(job==JOB_TOOL?"Working...":music_active?"ENTER: select | 2nd: refresh | CLEAR: back":"ENTER: select | CLEAR: back",10,224,COLOR_MUTED);
    }else if(tool_kind==TK_APP_DETAIL||tool_kind==TK_GAME){
        if(app_valid){
            static const uint8_t colors[]={COLOR_BG,COLOR_BAR,COLOR_AI,COLOR_FOCUS,COLOR_HIGHLIGHT,COLOR_WARN,COLOR_WHITE,COLOR_INPUT};
            uint8_t w=tool_kind==TK_GAME?10:8,h=8,scale=tool_kind==TK_GAME?18:9;
            int x=tool_kind==TK_GAME?70:15,y=35;
            for(uint8_t iy=0;iy<h;iy++)for(uint8_t ix=0;ix<w;ix++){
                uint8_t c=app_view[iy*w+ix];
                rect(x+ix*scale,y+iy*scale,scale-1,scale-1,colors[c]);
            }
        }
        if(tool_kind==TK_GAME){
            wrap_at(tool_text,10,183,300,COLOR_WHITE,3);
            text_at("Arrows: move | CLEAR: back",10,224,COLOR_MUTED);
        }else{
            wrap_at(tool_text,98,35,210,COLOR_WHITE,10);
            text_at(app_installed==2?"ENTER: update | DEL: uninstall":app_installed?"ENTER: open | DEL: uninstall":"ENTER: approve & install",12,211,COLOR_MUTED);
            text_at("CLEAR: back",12,224,COLOR_MUTED);
        }
    }else if(tool_kind==TK_DASHBOARD){
        wrap_at(tool_text[0]?tool_text:"Starting local HTTPS dashboard...",10,31,300,COLOR_WHITE,12);
        text_at("Same Wi-Fi. Certificate is self-signed.",10,193,COLOR_WARN);
        text_at("2nd: close dashboard  CLEAR: back",10,224,COLOR_MUTED);
    }else if(tool_kind==TK_ROLLBACK){
        wrap_at("Restore retained previous Pi software. This requires updated bootstrap. Then use ALPHA in P84UPD to restore matching calculator firmware. Saved chats stay on the Pi.",14,40,292,COLOR_WHITE,9);
        text_at("ENTER: continue   CLEAR: cancel",14,224,COLOR_MUTED);
    }else{
        for(uint8_t i=0;i<tool_count;i++){
            int y=31+i*28;rounded(8,y,304,26,COLOR_AI);
            if(i==tool_selection)outline(8,y,304,26,COLOR_HIGHLIGHT);
            int left=15;
            if(tool_kind>=TK_STORE){
                static const uint8_t colors[]={COLOR_BG,COLOR_BAR,COLOR_AI,COLOR_FOCUS,COLOR_HIGHLIGHT,COLOR_WARN,COLOR_WHITE,COLOR_INPUT};
                if(row_icon_mask&(1<<i)){for(uint8_t py=0;py<8;py++)for(uint8_t px=0;px<8;px++)rect(12+3*px,y+1+3*py,3,3,colors[row_icons[i][py*8+px]]);}
                else{rounded(12,y+2,22,22,COLOR_INPUT);text_at("?",20,y+10,COLOR_FOCUS);}
                left=43;
            }
            wrap_at(tool_rows[i].title,left,y+3,302-left,COLOR_WHITE,1);
            wrap_at(tool_rows[i].desc,left,y+15,302-left,COLOR_MUTED,1);
        }
        if(!tool_count)text_at(job==JOB_TOOL?"Loading...":"No items found.",16,39,COLOR_MUTED);
        const char *hint=tool_kind==TK_WIFI?"ALPHA saved | 2nd scan | LEFT/RIGHT":
            tool_kind==TK_SAVED_WIFI?"ALPHA nearby | ENTER connect":
            tool_kind==TK_FAVORITES?"ENTER use | 2nd add | DEL delete":
            tool_kind==TK_SEARCH?"ENTER open | ALPHA search again":
            tool_kind==TK_GALLERY?"ENTER view photo | LEFT/RIGHT":
            tool_kind==TK_UPDATES?"ENTER review | 2nd update all":tool_kind==TK_MY_APPS?"ENTER open | ALPHA details | 2nd store":tool_kind==TK_STORAGE?"ENTER details | CLEAR back":tool_kind>=TK_STORE?"ENTER details | 2nd apps | ALPHA sort":
            "ENTER select | Configure in dashboard";
        text_at(hint,10,211,COLOR_MUTED);
        char page[30];snprintf(page,sizeof page,"Page %u%s",(unsigned)tool_page+1,tool_more?" >":"");
        text_at(page,10,224,COLOR_MUTED);text_at("CLEAR: back",230,224,COLOR_MUTED);
    }
    if(notice[0]){rect(6,184,308,23,COLOR_BAR);wrap_at(notice,10,188,300,COLOR_WARN,2);}
    if(tool_confirm){
        rect(8,155,304,60,COLOR_BAR);outline(8,155,304,60,COLOR_WARN);
        wrap_at(tool_kind==TK_ROLLBACK?"Roll back Pi software now?":tool_kind==TK_FAVORITES?"Delete this favorite?":tool_kind==TK_APP_DETAIL?(tool_confirm==2?"Remove app AND saved data?":"Uninstall app, keep saved data?"):"Switch Wi-Fi? Connection may drop.",15,162,290,COLOR_WARN,2);
        text_at(tool_kind==TK_APP_DETAIL?"ENTER confirm | DEL data | CLEAR cancel":"ENTER confirm     CLEAR cancel",15,197,COLOR_WHITE);
    }
}
static uint8_t hub_index(void){return screen==SCREEN_AI_HOME?1:screen==SCREEN_SETTINGS?2:0;}
static void hub_icon(uint8_t i,int x,int y,uint8_t color){
    static const uint8_t glyphs[][8]={
        {0x10,0x10,0x7c,0x38,0x7c,0x10,0x10,0},      // spark
        {0x18,0x3c,0xff,0x81,0x99,0x99,0x81,0xff},   // camera
        {0x00,0x66,0x66,0x00,0x66,0x66,0x00,0},     // apps
        {0x18,0x24,0x7e,0x42,0x42,0x42,0x7e,0},      // store
        {0x3c,0x42,0x02,0x1c,0x10,0x00,0x10,0},      // help
        {0x18,0x5a,0x3c,0xe7,0xe7,0x3c,0x5a,0x18},   // settings
        {0x18,0x18,0x5a,0x42,0x42,0x66,0x3c,0},      // power
        {0xf0,0x90,0x94,0x9e,0x9f,0x94,0x90,0xf0},   // exit
        {0x00,0x7e,0x81,0x3c,0x42,0x18,0x18,0},      // wi-fi
        {0x3c,0x66,0xc3,0xc3,0xc3,0x7e,0x1c,0},      // theme
        {0x18,0x3c,0x7e,0x18,0x18,0x18,0x7e,0},      // update
        {0x7e,0x42,0x42,0x7e,0x42,0x5a,0x7e,0},      // storage
        {0x3c,0x42,0x18,0x00,0x18,0x18,0x42,0x3c},   // device
        {0x7e,0x42,0x5a,0x5a,0x42,0x7e,0x20,0},      // chat
    };
    for(uint8_t py=0;py<8;py++)for(uint8_t px=0;px<8;px++)if(glyphs[i][py]&(0x80>>px))rect(x+3*px,y+3*py,3,3,color);
}
static void draw_home(void){
    static const char *const names[3][8]={
        {"AI Assistant","Camera","Apps","App Store","Help","Settings","Power","Exit Pi84"},
        {"Continue chat","New chat","Saved chats","Chat tools","AI settings","Usage & limits"},
        {"Wi-Fi & Internet","Appearance","Software update","Advanced","Storage","Device info"}
    };
    static const uint8_t icons[3][8]={{0,1,2,3,4,5,6,7},{13,0,2,5,5,12},{8,9,10,5,11,12}};
    uint8_t h=hub_index(),cols=h?2:4,total=h?6:8;
    header("");
    for(uint8_t i=0;i<total;i++){
        int width=h?148:74,height=h?50:76,x=(h?9:5)+(h?154:78)*(i%cols),y=32+(h?56:82)*(i/cols);
        rounded(x,y,width,height,i==hub_tiles[h]?COLOR_INPUT:COLOR_AI);
        if(i==hub_tiles[h])outline(x,y,width,height,COLOR_HIGHLIGHT);
        hub_icon(icons[h][i],x+(h?10:25),y+(h?12:9),i==hub_tiles[h]?COLOR_HIGHLIGHT:COLOR_FOCUS);
        const char *name=names[h][i];
        if(h)wrap_at(name,x+41,y+(gfx_GetStringWidth(name)>width-46?15:21),width-46,COLOR_WHITE,2);
        else wrap_at(name,x+3,y+43,width-6,COLOR_WHITE,2);
    }
    if(notice[0])wrap_at(notice,10,201,300,COLOR_WARN,1);
    text_at(h?"Arrows select | ENTER open | CLEAR back":"ENTER open | MODE settings | CLEAR exit",8,224,COLOR_MUTED);
    if(screen==SCREEN_HOME&&offered_version)draw_update_offer();
}
static void wipe_terminal_input(void){
    // Clear the entire buffer, not just the visible password/draft.
    for(volatile char *p=input;p<input+sizeof input;p++)*p=0;
    input_len=cursor=0;tool_edit=TE_NONE;typing_mode=symbol_mode=0;
}
static void draw_terminal(void){
    header("SSH terminal");
    const char *state=term.inflight==TERM_CLOSE||term.pending==TERM_CLOSE?"Closing session...":
        term.inflight==TERM_START?"Connecting to local SSH...":!term.alive?"SSH session closed":
        !term.ready?"Waiting for login prompt":term.secret?"Password / hidden input":term.authenticated?"Connected to local Pi":"SSH login";
    text_at(state,10,34,COLOR_FOCUS);
    const char *body=incoming_text;
    uint16_t max=document_max_scroll(body,char_width);
    if(term.follow||doc_scroll>max)doc_scroll=max;
    rounded(6,48,308,140,COLOR_AI);
    uint16_t pos=0,len=strlen(body),line_num=0;
    while(pos<len&&line_num<doc_scroll+DOCUMENT_LINES){
        line_t l=text_line(body,len,pos,DOCUMENT_WIDTH,char_width);
        if(l.next<=pos)break;
        if(line_num>=doc_scroll)draw_line(body,l,12,53+(line_num-doc_scroll)*11,COLOR_WHITE);
        line_num++;pos=l.next;
    }
    if(max){rect(307,51,3,133,COLOR_INPUT);uint16_t thumb=133UL*DOCUMENT_LINES/(max+DOCUMENT_LINES);rect(307,51+(uint32_t)(133-thumb)*doc_scroll/max,3,thumb,COLOR_FOCUS);}
    if(term.editing){
        rounded(6,191,308,20,COLOR_INPUT);
        char shown[241];uint16_t begin=cursor,w=0;
        while(begin&&w+char_width(term.mask?'*':input[begin-1])<260){begin--;w+=char_width(term.mask?'*':input[begin]);}
        uint16_t end=begin,used=0;
        while(end<input_len&&used+char_width(term.mask?'*':input[end])<286){shown[end-begin]=term.mask?'*':input[end];used+=char_width(shown[end-begin]);end++;}
        shown[end-begin]=0;text_at(shown,12,197,COLOR_WHITE);rect(12+w,194,1,12,COLOR_FOCUS);
        const char *mode=symbol_mode==2?"SYM2":symbol_mode?"SYM1":typing_mode==0?"abc":typing_mode==1?"ABC":"123";
        text_at(mode,8,214,COLOR_MUTED);
        text_at(term.mask?"Hidden input":"Visible command",66,214,term.mask?COLOR_WARN:COLOR_FOCUS);
        text_at("ENTER send  MODE mask  CLEAR cancel",8,228,COLOR_MUTED);
    }else{
        if(notice[0])wrap_at(notice,10,194,300,COLOR_WARN,2);
        else if(term.pending==TERM_SEND||term.inflight==TERM_SEND)text_at("Sending line...",10,199,COLOR_FOCUS);
        else if(term.alive&&term.ready)text_at("ENTER: type a command",10,199,COLOR_FOCUS);
        text_at("UP/DOWN scroll  2nd stop  CLEAR exit",8,224,COLOR_MUTED);
    }
}
static void draw(void) {
    if(screen!=SCREEN_LIVE||!live_valid||!live_zoom)gfx_FillScreen(COLOR_BG);
    switch(screen) {
        case SCREEN_HOME:case SCREEN_AI_HOME:case SCREEN_SETTINGS:draw_home();break;
        case SCREEN_TERMINAL:draw_terminal();break;
        case SCREEN_CHAT:draw_chat();if(offered_version)draw_update_offer();break;
        case SCREEN_EDIT:draw_edit();break;
        case SCREEN_PREVIEW:draw_preview();break;
        case SCREEN_MENU:draw_menu();break;
        case SCREEN_INFO:draw_info();break;
        case SCREEN_PREF:draw_pref();break;
        case SCREEN_LIST:draw_list();break;
        case SCREEN_USAGE:draw_usage();break;
        case SCREEN_LIVE:draw_live();break;
        case SCREEN_TOKEN:draw_token();break;
        case SCREEN_UPDATE:draw_update();break;
        case SCREEN_HELP:draw_help();break;
        case SCREEN_GUIDE:case SCREEN_RELEASE_NOTES:draw_document();break;
        case SCREEN_THEME:draw_theme();break;
        case SCREEN_COLOR:draw_color();break;
        case SCREEN_SETUP_CONFIRM:draw_setup_confirm();break;
        case SCREEN_DISPLAY:draw_display();break;
        case SCREEN_SYSTEM:draw_system();break;
        case SCREEN_POWER:draw_power();break;
        case SCREEN_POWER_CONFIRM:draw_power_confirm();break;
        case SCREEN_POWER_RESULT:draw_power_result();break;case SCREEN_TOOLS:draw_tools();break;
    }
    // Don't block input while the background download is running, but
    // keep the warning visible across menus and chat until cleared by Pi.
    if(screen!=SCREEN_UPDATE&&(update_activity||auto_restart||update_wait_restart))
        power_warning(0);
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
    if(auto_restart){note("Pi restarting - please wait");return false;}
    if(!pi_seen) { note("Pi not connected");return false; }
    if(job!=JOB_NONE) { note("Wait for current request");return false; }
    uint16_t id=next_id();
    if(!queue_packet(kind,id,bytes,len)) { note("USB busy - try again");return false; }
    active_id=id;job=type;if(type==JOB_CAPTURE||type==JOB_LIVE)preview_started=false;last_progress=clock();if(type!=JOB_TERMINAL||!len||((const uint8_t *)bytes)[0]!=TERM_POLL)notice[0]=0;dirty=true;
    return true;
}
static void put32(uint8_t *b,uint32_t v);
static bool terminal_action(uint8_t action,const char *data,uint16_t n){
    uint8_t b[242];if(n>240)return false;
    uint8_t head=1;b[0]=action;
    if(action==TERM_SEND&&term_modern){b[0]=5;head=2;b[1]=(term.ready?TERM_READY:0)|(term.secret?TERM_SECRET:0)|(term.authenticated?TERM_AUTH:0);}
    if(n)memcpy(b+head,data,n);
    bool was_dirty=dirty;
    bool sent=begin(P_TERMINAL,b,n+head,JOB_TERMINAL);
    for(volatile uint8_t *p=b;p<b+sizeof b;p++)*p=0;
    if(!sent)return false;
    term_sent(&term,action);term_poll=clock();screen=SCREEN_TERMINAL;
    if(action==TERM_POLL)dirty=was_dirty;
    if(action==TERM_SEND)wipe_terminal_input();
    return true;
}
static void open_edit(void);
static bool get_tools(uint8_t kind,uint16_t page){
    uint8_t b[103]={kind,(uint8_t)page,(uint8_t)(page>>8)};
    uint16_t len=3;
    if(kind==TK_SEARCH){size_t n=strlen(tool_query);memcpy(b+3,tool_query,n);len+=n;}
    if(!begin(P_TOOL_LIST,b,len,JOB_TOOL))return false;
    app_phase=255;app_done=app_total=app_rate=0;
    music_active=music_poll=music_art_valid=music_art_receiving=false;
    tool_kind=kind;app_mode=0;app_entry=false;app_nested=false;native_title[0]=0;row_icon_mask=0;tool_page=page;tool_count=tool_selection=tool_confirm=0;tool_more=false;tool_pending=0;
    tool_text[0]=0;screen=SCREEN_TOOLS;return true;
}
static bool tool_act(uint8_t action,const void *data,uint16_t n,job_t j){
    uint8_t b[INPUT_CAP+1];if(n>INPUT_CAP)return false;
    b[0]=action;if(n)memcpy(b+1,data,n);
    if(!begin(P_TOOL_ACTION,b,n+1,j))return false;
    app_phase=255;app_done=app_total=app_rate=0;
    tool_pending=action;return true;
}
static bool go_page(uint16_t page) {
    uint8_t data[2]={(uint8_t)page,(uint8_t)(page>>8)};
    if(!begin(P_CHAT_PAGE,data,2,JOB_PAGE))return false;
    page_newer=page<page_num;selecting=false;screen=SCREEN_CHAT;return true;
}
static bool go_list(uint16_t page) {
    uint8_t data[2]={(uint8_t)page,(uint8_t)(page>>8)};
    if(!begin(P_CHAT_LIST,data,2,JOB_LIST))return false;
    screen=SCREEN_LIST;list_count=0;list_select=0;confirm_delete=false;
    return true;
}
static void put32(uint8_t *b,uint32_t v){for(uint8_t i=0;i<4;i++)b[i]=(uint8_t)(v>>(8*i));}
static bool request_move(uint32_t target,bool commit) {
    if(target/6>65535UL)return false;
    uint8_t b[9];put32(b,move_id);put32(b+4,target);b[8]=commit?1:0;
    if(!begin(P_CHAT_MOVE,b,sizeof b,JOB_LIST))return false;
    move_pending_index=target;move_job=commit?MOVE_COMMIT:MOVE_PREVIEW;
    list_focus_id=move_id;
    return true;
}
static void cancel_move(void) {
    list_focus_id=move_id;
    list_page=(uint16_t)(move_origin/6);
    moving=false;move_job=MOVE_IDLE;list_refresh=true;
    note("Move cancelled");
}
static bool open_chat(uint32_t chat) {
    uint8_t data[4];put32(data,chat);
    if(!begin(P_CHAT_OPEN,data,4,JOB_PAGE))return false;
    page_newer=false;selecting=false;photo_attached=false;screen=SCREEN_CHAT;return true;
}
static bool request_system(void){
    if(!system_capable){note("Update Pi software for system information");return false;}
    uint8_t ext=1;
    if(!begin(P_SYSTEM_GET,&ext,platform_capable?1:0,JOB_SYSTEM))return false;
    last_system=clock();return true;
}
static void save_pref(void) {
    if(draft.model>1&&prefs.model!=2){note("Use AI providers to select custom");return;}
    if(photo_attached&&!(draft.model==1||(draft.model==2&&custom_vision))){note("Discard photo before switching");return;}
    uint8_t b[5]={draft.model,draft.effort,(uint8_t)draft.limit,(uint8_t)(draft.limit>>8),draft.length};
    begin(P_PREF_SET,b,5,JOB_PREF);
}
static uint32_t read32(const uint8_t *b){return (uint32_t)b[0]|((uint32_t)b[1]<<8)|((uint32_t)b[2]<<16)|((uint32_t)b[3]<<24);}
static void signal_update(uint8_t phase,uint16_t offset,const char *error) {
    if(!update_flow||!active_id)return;
    update_signal_id=active_id;update_signal[0]=phase;
    if(error){
        size_t n=strlen(error);if(n>112)n=112;
        memcpy(update_signal+1,error,n);update_signal_len=(uint8_t)n+1;
    }else{
        update_signal[1]=(uint8_t)offset;update_signal[2]=(uint8_t)(offset>>8);update_signal_len=3;
    }
    update_signal_pending=true;
}
static void open_updater(bool manual){
    if(job!=JOB_NONE){note("Wait for current request");return;}
    if(photo_attached){note("Discard attached photo before updating");return;}
    screen=SCREEN_UPDATE;update_auto_blocked=true;update_wait_restart=false;
    if(!updater_present()){note("Install P84UPD.8xp once using TI Connect CE, then retry.");return;}
    if(!updater_request(PI84_SLOT,PI84_VERSION,manual)){note("Could not prepare updater handoff. Open P84UPD directly.");return;}
    launch_updater=true;exiting=true;
}
static void check_update(bool manual) {
    rollback_request=false;
    if(manual){open_updater(true);return;}
    // Only a negotiated metadata probe may run in the large chat program.
    // Program data is handled by P84UPD after this program has exited.
    if(!prompt_capable||!update_capable)return;
    uint8_t b[6]={PI84_SLOT,(uint8_t)PI84_VERSION,(uint8_t)(PI84_VERSION>>8),(uint8_t)(PI84_VERSION>>16),(uint8_t)(PI84_VERSION>>24),29};
    if(!begin(P_UPDATE_CHECK,b,6,JOB_UPDATE))return;
    update_flow=true;update_manual=false;update_probe=true;update_signal_pending=false;
    update_checked=true;last_update_check=clock();
}
static void job_failure(const char *why) {
    if(job==JOB_TOOL)tool_pending=0;
    if(job==JOB_TERMINAL){term_reset(&term);wipe_terminal_input();screen=SCREEN_TERMINAL;}
    if(job==JOB_LOOK)sync_pending=0;
    if(job==JOB_CAPTURE)gallery_preview=false;
    if(job==JOB_UPDATE){
        if(!update_probe){signal_update(3,0,why);update_auto_blocked=true;screen=SCREEN_UPDATE;}
        update_wait_restart=false;update_probe=false;
    }
    if(job==JOB_CHAT) {
        if(count && !messages[count-1].user && messages[count-1].len)
            append_reply((const uint8_t*)"\n",1);
        append_reply((const uint8_t*)why,(uint16_t)strlen(why));
    }
    if(job==JOB_POWER)power_confirm=0;
    if(job==JOB_PAGE)page_ready=true;
    if(job==JOB_LIST&&moving){
        // A preview never alters storage. A failed commit may have received
        // its last frame late; reload the authoritative saved order.
        cancel_move();
    }
    saved_photo_view=false;
    job=JOB_NONE;active_id=0;preview_started=false;preview_received=0;
    page_receiving=false;incoming_len=0;
    if(screen==SCREEN_PREVIEW||screen==SCREEN_LIVE) {screen=standalone_camera?SCREEN_HOME:SCREEN_CHAT;live_valid=false;live_exit=live_shutter=false;}
    note(why);
}
static void disconnected(void) {
    auto_restart=false;
    if(usb_open) { usb_open=false;srl_Close(&serial_device); }
    if(pending_device) { usb_UnrefDevice(pending_device);pending_device=NULL; }
    for(size_t i=0;i<sizeof(tx_buf);i++)((volatile uint8_t *)tx_buf)[i]=0;
    look_capable=false;parser.used=tx_len=tx_pos=0; modern=page_ready=reload_page=false;usage_loaded=false;quota_values[4]=0xffffffffUL;live_valid=live_exit=live_shutter=false;selecting=false;pi_seen=false;ai_ready=false;photo_attached=false;update_checked=false;
    setup_ssid[0]=setup_password[0]=0;
    strcpy(status,"NO USB");strcpy(detail,"Waiting for Pi");
    if(job!=JOB_NONE) job_failure(job==JOB_UPDATE?"USB disconnected before update completed.":"USB disconnected");
    if(moving)cancel_move();
    camera_capable=platform_capable=move_capable=system_capable=power_capable=system_loaded=tools_capable=custom_vision=false;
    if(screen==SCREEN_TERMINAL){wipe_terminal_input();term_reset(&term);screen=SCREEN_MENU;incoming_text[0]=0;}
    system_disk=system_signal=255;strcpy(system_ip,"--");
    update_capable=prompt_capable=report_confirmed=update_signal_pending=false;
    offered_version=0;
    if(update_wait_restart){screen=SCREEN_UPDATE;note("Pi restarting; waiting for connection...");}
    if(screen==SCREEN_PREVIEW||screen==SCREEN_LIVE) screen=standalone_camera?SCREEN_HOME:SCREEN_CHAT;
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
        if(!strcmp(state,"SETUP") && strcmp(status,"SETUP") && (screen==SCREEN_CHAT||screen==SCREEN_HOME) && job==JOB_NONE)
            screen=SCREEN_INFO;
        snprintf(status,sizeof status,"%s",ready?"READY":state);
        snprintf(detail,sizeof detail,"%s",desc);
        strcpy(setup_ssid,ssid);strcpy(setup_password,pw);dirty=true;
    }
    ai_ready=ready;pi_seen=true;last_status=clock();
}
static void packet(uint8_t kind,uint16_t id,const uint8_t *data,uint16_t n) {
    if(kind==P_UPDATE_ACTIVITY&&id==0&&n==1&&data[0]<=2){
        if(update_activity!=data[0]){update_activity=data[0];dirty=true;}
        return;
    }
    if(kind==P_RESTART_QUERY&&id==0&&n==5&&data[0]<=1){
        if(pi_seen&&!auto_restart&&!exiting&&(screen==SCREEN_HOME||screen==SCREEN_CHAT)&&job==JOB_NONE&&
           !offered_version&&!photo_attached&&!selecting&&!menu_from_edit&&(page_ready||screen==SCREEN_HOME)&&
           elapsed(last_input,10000)&&tx_pos==tx_len&&queue_packet(P_RESTART_IDLE,0,data,n)){
            if(data[0]==1){if(update_activity)update_activity=2;auto_restart=true;auto_restart_at=clock();note("Pi updating - DO NOT POWER OFF");}
        }
        return;
    }
    if(kind==P_STATUS && id==0) { status_packet(data,n);return; }
    if(kind==P_UPDATE_CAPS&&id==0&&n==1&&data[0]==1){update_capable=true;return;}
    if(kind==P_FEATURES&&id==0&&n==1){
        platform_capable=(data[0]&128)!=0;
        bool move=(data[0]&1)!=0,sys=(data[0]&2)!=0,power=(data[0]&4)!=0;
        bool tool=(data[0]&8)!=0;look_capable=(data[0]&64)!=0;prompt_capable=(data[0]&0x30)==0x30;
        if(move_capable!=move||system_capable!=sys||power_capable!=power||tools_capable!=tool){
            move_capable=move;system_capable=sys;power_capable=power;tools_capable=tool;dirty=true;
        }
        return;
    }
    if(kind==P_CAMERA_CAPS&&id==0&&n==1&&data[0]==1){if(!camera_capable){camera_capable=true;dirty=true;}return;}
    if(kind==P_UPDATE_REPORT_OK&&id==0){report_confirmed=true;return;}
    if(kind==P_PROVIDER_STATE&&n>=1&&(id==0||id==active_id)){
        custom_vision=data[0]!=0;
        char label[96];copy_ascii(label,sizeof label,data+1,n-1);
        if(strcmp(label,provider_label)){usage_loaded=false;quota_values[4]=0xffffffffUL;}
        strcpy(provider_label,label);dirty=true;return;
    }
    if(kind==P_PREF_STATE&&n==5&&(id==0||id==active_id)) {
        uint16_t limit=(uint16_t)(data[2]|((uint16_t)data[3]<<8));
        bool valid=false;for(uint8_t i=0;i<6;i++)if(token_steps[i]==limit)valid=true;
        if(data[0]<=2&&data[1]<=3&&data[4]<=2&&valid) {
            bool changed=!modern||prefs.model!=data[0]||prefs.effort!=data[1]||prefs.limit!=limit||prefs.length!=data[4];
            if(prefs.model!=data[0])usage_loaded=false;
            modern=true;prefs=(preference_t){data[0],data[1],data[4],limit};
            if(changed)dirty=true;
            if(!camera_allowed()&&selection==0)selection=1;
        }
        return;
    }
    if(kind==P_QUOTA_STATE&&n==20&&(id==0||id==active_id)){for(uint8_t i=0;i<5;i++)quota_values[i]=read32(data+i*4);dirty=true;return;}
    if(kind==P_USAGE_STATE&&n==29&&(id==0||id==active_id)) {
        for(uint8_t i=0;i<6;i++)usage_values[i]=read32(data+4*i);
        usage_flags=data[24];retry_seconds=read32(data+25);usage_time=clock();usage_loaded=true;dirty=true;return;
    }
    if(!active_id||id!=active_id) return;
    last_progress=clock();
    if(kind==P_ERROR) {
        char error[112];copy_ascii(error,sizeof error,data,n);job_failure(error);return;
    }
    if(job==JOB_LOOK&&sync_pending==2&&kind==P_LOOK_STATE){
        look_t loaded;
        if(!look_decode(&loaded,data,n)){job_failure("Invalid Pi theme library");return;}
        look_draft=loaded;commit_look();sync_pending=0;return;
    }
    if(job==JOB_TOOL){
        if(kind==P_APP_PROGRESS&&tool_kind>=TK_STORE&&n==13&&data[0]<12){
            uint32_t done=read32(data+1),total=read32(data+5);
            if(done<=10000000UL&&total<=10000000UL&&(!total||done<=total)){app_phase=data[0];app_done=done;app_total=total;app_rate=read32(data+9);dirty=true;}
            return;
        }
        if(kind==P_APP_VIEW&&tool_kind==TK_STORAGE_SUMMARY&&n==21&&data[0]==3){
            for(uint8_t i=0;i<5;i++)storage_mib[i]=read32(data+1+i*4);
            dirty=true;return;
        }
        if(kind==P_APP_VIEW&&(tool_kind==TK_GAME||tool_kind==TK_BLUETOOTH)&&n>=4&&n<=43&&data[0]==4&&data[1]<=1&&data[2]<=1){
            music_active=music_poll=false;music_art_receiving=false;
            app_mode=4;app_entry=data[1];app_nested=data[2];app_valid=false;copy_ascii(native_title,sizeof native_title,data+3,n-3);dirty=true;return;
        }
        if(kind==P_APP_VIEW&&tool_kind==TK_GAME&&app_mode==4&&n==3&&data[0]==6&&data[1]<=1&&data[2]<=2){
            music_active=true;music_poll=data[1]!=0;music_last_poll=clock();
            music_art_receiving=data[2]==1;
            if(data[2]!=2)music_art_valid=false;
            music_art_offset=0;dirty=true;return;
        }
        if(kind==P_APP_VIEW&&tool_kind==TK_GAME&&app_mode==4&&n>=4&&data[0]==7){
            uint16_t offset=(uint16_t)(data[1]|((uint16_t)data[2]<<8));
            if(!music_active||!music_art_receiving||offset!=music_art_offset||n-3>MUSIC_ART_PIXELS-music_art_offset){
                music_art_valid=music_art_receiving=false;dirty=true;return;
            }
            for(uint16_t i=3;i<n;i++){
                if(data[i]<16||data[i]>231){music_art_valid=music_art_receiving=false;dirty=true;return;}
                music_art_put(music_art,music_art_offset++,data[i]);
            }
            if(music_art_offset==MUSIC_ART_PIXELS){music_art_receiving=false;music_art_valid=true;dirty=true;}
            return;
        }
        if(kind==P_APP_VIEW&&tool_kind>=TK_STORE&&n==66&&data[0]==5&&data[1]<6){
            for(uint8_t j=2;j<66;j++)if(data[j]>7)return;
            memcpy(row_icons[data[1]],data+2,64);row_icon_mask|=1<<data[1];dirty=true;return;
        }
        if(kind==P_APP_VIEW&&(tool_kind==TK_GAME||tool_kind==TK_BLUETOOTH)&&n==2&&data[0]==2&&data[1]<=1){
            app_mode=2;app_entry=data[1];app_valid=false;dirty=true;return;
        }
        if(kind==P_APP_VIEW&&(tool_kind==TK_APP_DETAIL||tool_kind==TK_GAME)){
            uint8_t mode=tool_kind==TK_GAME?1:0,w=mode?10:8;
            if(n!=3+w*8||data[0]!=mode||data[1]!=w||data[2]!=8){job_failure("Invalid app view");return;}
            for(uint8_t i=0;i<w*8;i++)if(data[i+3]>7){job_failure("Invalid app pixel");return;}
            memcpy(app_view,data+3,w*8);app_mode=mode;app_valid=true;dirty=true;return;
        }
        if(kind==P_TOOL_BEGIN&&n==4&&(data[0]==tool_kind||(tool_kind==TK_BLUETOOTH&&data[0]==TK_GAME))){
            tool_page=(uint16_t)(data[1]|((uint16_t)data[2]<<8));tool_more=data[3]!=0;tool_count=0;if(tool_pending!=TA_APP_REFRESH)tool_selection=0;dirty=true;return;
        }
        if(kind==P_TOOL_ROW&&n>=9&&tool_count<6){
            uint16_t at=8;while(at<n&&data[at]!='\n')at++;
            tool_rows[tool_count].id=read32(data);tool_rows[tool_count].aux=read32(data+4);
            copy_ascii(tool_rows[tool_count].title,41,data+8,at-8);
            copy_ascii(tool_rows[tool_count].desc,79,data+(at<n?at+1:at),at<n?n-at-1:0);
            tool_count++;dirty=true;return;
        }
        if(kind==P_TOOL_TEXT){
            uint16_t len=n<sizeof tool_text-1?n:sizeof tool_text-1;
            for(uint16_t i=0;i<len;i++)tool_text[i]=(data[i]=='\n'||(data[i]>=32&&data[i]<=126))?data[i]:'?';
            tool_text[len]=0;dirty=true;return;
        }
    }
    if(kind==P_SYSTEM_EXTRA&&job==JOB_SYSTEM&&n>=3&&n<=17){
        system_disk=data[0];system_signal=data[1];copy_ascii(system_ip,sizeof system_ip,data+2,n-2);dirty=true;return;
    }
    if((kind==P_TERMINAL_STATE||kind==P_TERMINAL_TEXT)&&job==JOB_TERMINAL){
        uint8_t head=kind==P_TERMINAL_STATE?2:1;
        if(n<head||data[0]>1||(head==2&&(data[1]&~7))){job_failure("Invalid terminal response");return;}
        // Legacy runtime remains conservative: use the upgraded Pi for
        // automatic command visibility. Do not reinterpret old headers.
        term_modern=head==2;
        uint8_t flags=head==2?data[1]:TERM_READY|TERM_SECRET;
        bool changed=term.alive!=(data[0]!=0)||term.ready!=((flags&TERM_READY)!=0)||term.secret!=((flags&TERM_SECRET)!=0)||term.authenticated!=((flags&TERM_AUTH)!=0);
        if(term_status(&term,data[0]!=0,flags)){wipe_terminal_input();note("SSH prompt changed. Re-enter text.");}
        uint16_t used=strlen(incoming_text),add=n-head;
        if(add>MSG_CAP)add=MSG_CAP;
        if(used+add>MSG_CAP){
            uint16_t cut=used+add-MSG_CAP;
            while(cut<used&&incoming_text[cut-1]!='\n')cut++;
            memmove(incoming_text,incoming_text+cut,used-cut+1);used-=cut;doc_scroll=0;
        }
        for(uint16_t i=0;i<add;i++)incoming_text[used+i]=(data[i+head]==10||(data[i+head]>=32&&data[i+head]<=126))?data[i+head]:' ';
        incoming_text[used+add]=0;
        if(add||changed)dirty=true;
        return;
    }
    if(kind==P_SYSTEM_STATE&&job==JOB_SYSTEM&&n==15){
        system_version=read32(data);
        system_temp=(int16_t)(data[4]|((uint16_t)data[5]<<8));
        system_total=(uint16_t)(data[6]|((uint16_t)data[7]<<8));
        system_available=(uint16_t)(data[8]|((uint16_t)data[9]<<8));
        system_cpu=data[10];system_uptime=read32(data+11);system_loaded=true;dirty=true;return;
    }
    if(job==JOB_UPDATE) {
        if(kind==P_UPDATE_PROGRESS) {
            if(!update_probe){copy_ascii(notice,sizeof notice,data,n);screen=SCREEN_UPDATE;dirty=true;}return;
        }
        if(kind==P_UPDATE_NONE) {
            if(update_probe){
                // A probe is never authorization to install. Only a valid,
                // newer offer can show the prompt; no packet launches P84UPD.
                update_probe=false;job=JOB_NONE;active_id=0;dirty=true;
                if(n==4&&!memcmp(data,"WAIT",4)){update_checked=false;return;}
                uint32_t v=update_offer_version(data,n);
                if(update_offer_wanted(PI84_VERSION,v,deferred_version)){
                    if((screen==SCREEN_CHAT||screen==SCREEN_HOME)&&!photo_attached){
                        offered_version=v;offer_select=false;offer_key_ready=false;
                    }else update_checked=false;
                }
                return;
            }
            if(n==7&&!memcmp(data,"RESTART",7)&&update_flow){
                signal_update(4,0,NULL);update_wait_restart=true;update_auto_blocked=false;
                update_checked=false;last_update_check=clock();screen=SCREEN_UPDATE;
                if(rollback_request){update_auto_blocked=true;update_wait_restart=false;note("Pi rolling back. Exit and hold 2nd while relaunching PI84.");}
                else note("Pi update verified. Restarting service...");
            }else if(n==4&&!memcmp(data,"WAIT",4)){
                update_checked=false;last_update_check=clock();
                if(update_manual||update_wait_restart){
                    update_wait_restart=true;screen=SCREEN_UPDATE;note("Pi verifying new release. Please wait...");
                }
            }else{
                if(update_manual||update_wait_restart){
                    screen=SCREEN_UPDATE;
                    if(n)copy_ascii(notice,sizeof notice,data,n);
                    else note("Calculator is up to date with the Pi.");
                }
                update_wait_restart=false;
            }
            job=JOB_NONE;active_id=0;dirty=true;return;
        }
        if(kind==P_UPDATE_BEGIN||kind==P_UPDATE_DATA||kind==P_UPDATE_END||kind==P_UPDATE_READY){
            job_failure("Program transfer requires P84UPD. Use MODE > Check for update.");
        }
        return;
    }
    if(kind==P_LIST_BEGIN&&job==JOB_LIST&&n==3) {
        list_page=(uint16_t)(data[0]|((uint16_t)data[1]<<8));list_more=data[2]!=0;list_count=0;dirty=true;return;
    }
    if(kind==P_LIST_ROW&&job==JOB_LIST&&n>=8&&list_count<6) {
        chat_rows[list_count].id=read32(data);chat_rows[list_count].count=read32(data+4);
        copy_ascii(chat_rows[list_count].title,sizeof chat_rows[list_count].title,data+8,n-8);
        list_count++;dirty=true;return;
    }
    if(kind==P_PAGE_BEGIN&&job==JOB_PAGE&&n==7) {
        chat_id=read32(data);page_num=(uint16_t)(data[4]|((uint16_t)data[5]<<8));page_more=data[6]!=0;
        count=0;scroll=0;follow=!page_newer;page_newer=false;selecting=false;page_receiving=true;incoming_len=0;dirty=true;return;
    }
    if(kind==P_CHAT_TITLE&&job==JOB_PAGE) {copy_ascii(chat_title,sizeof chat_title,data,n);return;}
    if(kind==P_MESSAGE_BEGIN&&job==JOB_PAGE&&page_receiving&&n==6) {
        incoming_id=read32(data);incoming_user=data[4]==0;incoming_photo=data[5]!=0;incoming_len=0;incoming_text[0]=0;return;
    }
    if(kind==P_MESSAGE_DATA&&job==JOB_PAGE&&page_receiving) {
        if(n>MSG_CAP-incoming_len)n=MSG_CAP-incoming_len;
        for(uint16_t i=0;i<n;i++)incoming_text[incoming_len++]=(data[i]=='\n'||(data[i]>=32&&data[i]<=126))?data[i]:'?';
        incoming_text[incoming_len]=0;return;
    }
    if(kind==P_MESSAGE_END&&job==JOB_PAGE&&page_receiving) {
        message_t *m=add_message(incoming_user,incoming_text);m->id=incoming_id;m->photo=incoming_photo;
        incoming_len=0;incoming_text[0]=0;return;
    }
    if(kind==P_CHUNK && job==JOB_CHAT) append_reply(data,n);
    else if(kind==P_DONE && job!=JOB_CAPTURE) {
        if(job==JOB_TERMINAL){
            uint8_t action=term.inflight;term.inflight=TERM_IDLE;
            if(action==TERM_CLOSE){term_reset(&term);wipe_terminal_input();incoming_text[0]=0;screen=SCREEN_MENU;}
            job=JOB_NONE;active_id=0;if(action!=TERM_POLL)dirty=true;return;
        }
        if(job==JOB_TOOL){
            if(tool_pending==TA_FAV_GET||(!tool_pending&&tool_kind==TK_INSTRUCTIONS)){
                uint8_t edit=tool_pending==TA_FAV_GET?TE_NONE:TE_INSTRUCTIONS;
                open_edit();tool_edit=edit;strcpy(input,tool_text);cursor=input_len=strlen(input);
            }else if(tool_pending==TA_FAV_SAVE||tool_pending==TA_FAV_DELETE||tool_pending==TA_INSTRUCTIONS){
                if(menu_from_edit){screen=SCREEN_EDIT;menu_from_edit=false;}
                else screen=SCREEN_MENU;
                note("Saved");
            }else if(tool_pending==TA_CONNECT){note("Switching Wi-Fi...");}
            else if(tool_pending==TA_PROVIDER){note("Provider selected");}
            else if(tool_pending==TA_DASHBOARD_CLOSE){screen=SCREEN_MENU;tool_text[0]=0;note("Dashboard closed");}
            else if(tool_pending==TA_APP_INSTALL)app_installed=1;
            else if(tool_pending==TA_APP_REMOVE||tool_pending==TA_APP_REMOVE_DATA)app_installed=0;
            else if(tool_pending==TA_APP_UPDATE_ALL)note(tool_text);
            if(tool_pending==TA_APP_REFRESH&&tool_selection>=tool_count)tool_selection=tool_count?tool_count-1:0;
            tool_pending=0;
        }
        if(job==JOB_PREF) {draft=prefs;note(prefs.model==0?"Saved. Camera disabled.":"Settings saved");}
        if(job==JOB_POWER){screen=SCREEN_POWER_RESULT;note("Power action scheduled");}
        if(job==JOB_RENAME) {
            list_focus_id=rename_id;rename_id=0;list_refresh=true;screen=SCREEN_LIST;
            note("Conversation renamed");
        }
        if(job==JOB_LOOK&&sync_pending==1)note("Theme library sent to Pi");
        sync_pending=0;
        if(job==JOB_LIST) {
            if(list_focus_id){
                list_select=0;
                for(uint8_t i=0;i<list_count;i++)if(chat_rows[i].id==list_focus_id){list_select=i+1;break;}
                list_focus_id=0;
            }
            if(move_job!=MOVE_IDLE) {
                move_index=move_pending_index;
                if(!list_select){moving=false;list_refresh=true;note("Conversation list changed. Reloading.");}
                else if(move_job==MOVE_COMMIT){moving=false;note("Order saved");}
                move_job=MOVE_IDLE;
            }
        }
        if(job==JOB_PAGE) {page_ready=true;page_receiving=false;reload_page=false;photo_attached=false;clamp_scroll();}
        if(job==JOB_CHAT) {
            if(modern){reload_page=true;page_newer=false;}
            photo_attached=false;
            if(count&&!messages[count-1].len) append_reply((const uint8_t*)"No text returned.",(uint16_t)strlen("No text returned."));
        }
        job=JOB_NONE;active_id=0;dirty=true;
    } else if(kind==P_PREVIEW_BEGIN && (job==JOB_CAPTURE||job==JOB_LIVE)) {
        preview_received=0;
        preview_started=n==2&&((data[0]==PW&&data[1]==PH)||
            (job==JOB_LIVE&&camera_capable&&data[0]==PW/2&&data[1]==PH/2));
        if(preview_started){
            preview_image.width=data[0];preview_image.height=data[1];
            preview_expected=(uint16_t)data[0]*data[1];
        }else live_valid=false;
    } else if(kind==P_PREVIEW_DATA && (job==JOB_CAPTURE||job==JOB_LIVE) && preview_started) {
        if(n<2) {preview_started=live_valid=false;return;}
        uint16_t offset=(uint16_t)(data[0]|((uint16_t)data[1]<<8));
        if(offset!=preview_received||n-2>preview_expected-preview_received) {preview_started=live_valid=false;return;}
        // Only the 216-colour cube is accepted, never UI palette entries.
        for(uint16_t i=2;i<n;i++) preview[preview_received++]=(data[i]>=16&&data[i]<=231)?data[i]:16;
    } else if(kind==P_PREVIEW_END && job==JOB_CAPTURE) {
        if(!preview_started||preview_received!=sizeof preview) {job_failure("Incomplete photo preview");return;}
        job=JOB_NONE;active_id=0;preview_select=1;screen=SCREEN_PREVIEW;dirty=true;
    } else if(kind==P_LIVE_END&&job==JOB_LIVE) {
        if(!preview_started||preview_received!=preview_expected){job_failure("Incomplete live frame");return;}
        job=JOB_NONE;active_id=0;live_valid=true;dirty=true;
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
    if(tx_pos==tx_len&&update_signal_pending){
        if(queue_packet(P_UPDATE_ACK,update_signal_id,update_signal,update_signal_len))update_signal_pending=false;
    }
    if(tx_pos<tx_len) {
        int written=srl_Write(&serial_device,tx_buf+tx_pos,tx_len-tx_pos);
        if(written<0) {disconnected();return;}
        tx_pos+=(uint16_t)written;
        if(tx_pos==tx_len)memset(tx_buf,0,tx_len);
    }
    for(uint8_t i=0;i<8;i++) {
        int bytes=srl_Read(&serial_device,rx_buf,sizeof rx_buf);
        if(bytes<0){disconnected();return;}
        if(!bytes) break;
        parser_feed(&parser,rx_buf,(size_t)bytes,packet);
        if(exiting)return;
    }
    // Verification/flash readback can occupy the CPU for several seconds.
    // The bounded update progress timeout governs active OTA instead.
    if(pi_seen && job!=JOB_UPDATE && elapsed(last_status,9000)) {
        auto_restart=false;pi_seen=ai_ready=false;photo_attached=false;update_checked=false;modern=page_ready=false;
        if(screen==SCREEN_PREVIEW||screen==SCREEN_LIVE) screen=standalone_camera?SCREEN_HOME:SCREEN_CHAT;
        offered_version=0;strcpy(status,"NO PI");update_capable=prompt_capable=report_confirmed=false;camera_capable=platform_capable=move_capable=system_capable=power_capable=system_loaded=tools_capable=custom_vision=false;
    if(screen==SCREEN_TERMINAL){wipe_terminal_input();term_reset(&term);screen=SCREEN_MENU;incoming_text[0]=0;}
    system_disk=system_signal=255;strcpy(system_ip,"--");
        if(moving)cancel_move();
        if(job!=JOB_NONE) job_failure("Pi stopped responding");
        if(screen==SCREEN_TERMINAL){incoming_text[0]=0;screen=SCREEN_MENU;}
        dirty=true;
    }
    if(auto_restart&&elapsed(auto_restart_at,15000)){auto_restart=false;update_checked=false;note("Pi reconnecting - check again shortly");}
    // ACKs have priority over periodic hello, UI actions, and new work.
    if(update_signal_pending)return;
    // Repeat infrequently even after an ACK: the Pi process can restart
    // without the physical CDC device disconnecting or losing status for 9s.
    if(!auto_restart&&pi_seen&&update_capable&&job==JOB_NONE&&tx_pos==tx_len&&(!last_report||elapsed(last_report,report_confirmed?15000:2000))){
        uint8_t b[11]={PI84_SLOT};put32(b+1,PI84_VERSION);b[5]=receipt_state;b[6]=receipt_slot;put32(b+7,receipt_version);
        if(queue_packet(P_UPDATE_REPORT,0,b,sizeof b))last_report=clock();
    }
    if(!auto_restart&&pi_seen&&prompt_capable&&update_capable&&!update_auto_blocked&&!offered_version&&
       (!update_checked||elapsed(last_update_check,120000))&&job==JOB_NONE&&(screen==SCREEN_CHAT||screen==SCREEN_HOME)&&
       !photo_attached&&!selecting&&tx_pos==tx_len&&(!last_update_check||elapsed(last_update_check,15000)))check_update(false);
    if(!auto_restart&&modern&&pi_seen&&job==JOB_NONE&&tx_pos==tx_len&&!offered_version) {
        if(screen==SCREEN_SYSTEM&&system_capable&&elapsed(last_system,3000))request_system();
        else if(screen==SCREEN_TERMINAL){
            if(term.pending!=TERM_IDLE){
                uint8_t a=term.pending;
                terminal_action(a,a==TERM_SEND?input:NULL,a==TERM_SEND?input_len:0);
            }else if(term.alive&&elapsed(term_poll,130))terminal_action(TERM_POLL,NULL,0);
        }
        else if(screen==SCREEN_LIVE) {
            uint8_t standalone=1;
            if(live_exit) {if(begin(P_LIVE_STOP,NULL,0,JOB_OTHER)){screen=standalone_camera?SCREEN_HOME:SCREEN_CHAT;live_exit=live_shutter=false;}}
            else if(live_shutter) {if(begin(P_CAPTURE,&standalone,standalone_camera?1:0,JOB_CAPTURE)){screen=SCREEN_LIVE;live_shutter=false;}}
            else if(elapsed(last_live,camera_capable?50:66)) {
                uint8_t b[]={standalone_camera,live_fast,live_magnify};
                if(begin(P_LIVE_FRAME,b,camera_capable?3:(standalone_camera?1:0),JOB_LIVE))last_live=clock();
            }
        } else if(screen==SCREEN_CHAT&&!photo_attached&&!selecting&&(!page_ready||reload_page)) {
            if(begin(P_CHAT_CURRENT,NULL,0,JOB_PAGE))reload_page=false;
        } else if(screen==SCREEN_LIST&&list_refresh) {
            if(go_list(list_page))list_refresh=false;
        }
    }
    if(screen==SCREEN_USAGE&&elapsed(last_draw,1000))dirty=true;
    if(screen==SCREEN_TOOLS&&app_loading()&&elapsed(last_draw,100))dirty=true;
    if(elapsed(last_hello,2000) && tx_pos==tx_len) {
        if(queue_packet(P_HELLO,0,"PI84/1",6)) last_hello=clock();
    }
    if(job!=JOB_NONE && elapsed(last_progress,job==JOB_UPDATE?150000:job==JOB_TERMINAL?6000:100000)) {
        queue_packet(P_CANCEL,active_id,NULL,0);
        job_failure("Request timed out");
    }
}
typedef struct {kb_lkey_t key;char alpha;char number;char symbol;} keymap_t;
static const keymap_t keys[]={
 {kb_KeyMath,'a',0,'['},{kb_KeyApps,'b',0,']'},{kb_KeyPrgm,'c',0,'{'},{kb_KeyVars,0,0,'}'},
 {kb_KeyRecip,'d',0,'<'},{kb_KeySin,'e',0,'>'},{kb_KeyCos,'f',0,'='},{kb_KeyTan,'g',0,'!'},
 {kb_KeyPower,'h','^','?'},{kb_KeySquare,'i',0,':'},{kb_KeyComma,'j',',',';'},{kb_KeyLParen,'k','(','('},
 {kb_KeyRParen,'l',')',')'},{kb_KeyDiv,'m','/','/'},{kb_KeyLog,'n',0,'@'},{kb_Key7,'o','7','7'},
 {kb_Key8,'p','8','8'},{kb_Key9,'q','9','9'},{kb_KeyMul,'r','*','*'},{kb_KeyLn,'s',0,'#'},
 {kb_Key4,'t','4','4'},{kb_Key5,'u','5','5'},{kb_Key6,'v','6','6'},{kb_KeySub,'w','-','-'},
 {kb_KeySto,'x',0,'_'},{kb_Key1,'y','1','1'},{kb_Key2,'z','2','2'},{kb_Key3,0,'3','3'},
 {kb_KeyAdd,0,'+','+'},{kb_Key0,' ','0',' '},{kb_KeyDecPnt,':','.', '.'},{kb_KeyChs,'?', '-', '\''}
};
static void reset_input(void) {input_len=cursor=0;input[0]=0;typing_mode=0;symbol_mode=false;}
static void open_edit(void) {reset_input();tool_edit=0;edit_id=rename_id=0;edit_photo=false;screen=SCREEN_EDIT;dirty=true;}
static void insert_char(char c) {
    if(!c||input_len>=(tool_edit==TE_THEME_NAME?12:rename_id?40:tool_edit==TE_SEARCH?100:tool_edit==TE_TERMINAL?240:INPUT_CAP)) return;
    memmove(input+cursor+1,input+cursor,input_len-cursor+1);
    input[cursor++]=c;input_len++;dirty=true;
}
static void send_input(void) {
    uint8_t data[INPUT_CAP+4];
    if(tool_edit==TE_APP){
        if(input_len&&tool_act(TA_APP_INPUT,input,input_len,JOB_TOOL)){reset_input();tool_edit=TE_NONE;screen=SCREEN_TOOLS;}
        return;
    }
    if(tool_edit==TE_THEME_NAME){
        if(!input_len)return;
        strcpy(look_draft.custom[look_draft.active-THEME_COUNT].name,input);
        tool_edit=0;screen=SCREEN_THEME;commit_look();return;
    }
    if(tool_edit==TE_SEARCH){
        if(!input_len)return;
        snprintf(tool_query,sizeof tool_query,"%.100s",input);
        if(get_tools(TK_SEARCH,0))tool_edit=0;
        return;
    }
    if(tool_edit==TE_FAVORITE||tool_edit==TE_INSTRUCTIONS){
        if(tool_act(tool_edit==TE_FAVORITE?TA_FAV_SAVE:TA_INSTRUCTIONS,input,input_len,JOB_TOOL))tool_edit=0;
        return;
    }
    if(rename_id) {
        if(!input_len)return;
        put32(data,rename_id);memcpy(data+4,input,input_len);
        begin(P_CHAT_RENAME,data,input_len+4,JOB_RENAME);
        return;
    }
    if(!input_len&&!photo_attached&&!edit_photo)return;
    if(!ai_ready){note("AI offline - open setup");return;}
    if(modern&&retry_left()&&usage_loaded){note("Rate limit - see usage page");return;}
    if(edit_id) {
        if(edit_photo&&!camera_allowed()){note("Photo requires a vision model");return;}
        put32(data,edit_id);memcpy(data+4,input,input_len);
        if(!begin(P_EDIT_CHAT,data,input_len+4,JOB_CHAT))return;
        count=0;scroll=0;
    } else if(!begin(photo_attached?P_IMAGE_CHAT:P_CHAT,input,input_len,JOB_CHAT))return;
    follow=true;selecting=false;
    char bubble[INPUT_CAP+16];
    snprintf(bubble,sizeof bubble,"%s%s",(photo_attached||edit_photo)?"[Photo] ":"",input);
    add_message(true,bubble);add_message(false,"");
    edit_id=0;edit_photo=false;reset_input();screen=SCREEN_CHAT;dirty=true;
}
static void choose_message(void) {
    if(selected_message>=count||!messages[selected_message].user||!messages[selected_message].id){note("Select a saved user message");return;}
    message_t *m=&messages[selected_message];
    if(m->photo&&!camera_allowed()){note("Photo requires a vision model");return;}
    open_edit();edit_id=m->id;edit_photo=m->photo;selecting=false;
    const char *t=m->body;
    if(m->photo&&!strncmp(t,"[Photo] ",8))t+=8;
    snprintf(input,sizeof input,"%.*s",INPUT_CAP,t);input_len=cursor=(uint16_t)strlen(input);
}
static void scroll_selected(void) {
    int y=7;
    for(uint8_t i=0;i<selected_message;i++)y+=messages[i].height+display_gap(display);
    follow=false;
    if(y<scroll)scroll=y;
    else if(y+messages[selected_message].height>scroll+CHAT_H)scroll=y;
    clamp_scroll();
}
static void drop_photo(void) {
    photo_attached=false;
    if(job==JOB_NONE && pi_seen) begin(P_DISCARD,NULL,0,JOB_OTHER);
}
static void edit_key(kb_lkey_t key){
        if(key==kb_KeyLeft){if(cursor) cursor--;}
        else if(key==kb_KeyRight){if(cursor<input_len)cursor++;}
        else if(key==kb_KeyUp)cursor=0;
        else if(key==kb_KeyDown)cursor=input_len;
        else if(key==kb_KeyDel&&cursor){
            memmove(input+cursor-1,input+cursor,input_len-cursor+1);--cursor;--input_len;
        } else if(key==kb_KeyAlpha){typing_mode=(typing_mode+1)%3;symbol_mode=false;}
        else if(key==kb_Key2nd) symbol_mode=(symbol_mode+1)%3;
        else for(uint8_t i=0;i<sizeof keys/sizeof keys[0];i++) if(key==keys[i].key) {
            char c=symbol_mode?keys[i].symbol:typing_mode==2?keys[i].number:keys[i].alpha;
            if(symbol_mode==2){const char *extra="$%&|\\\"~`:;";char a=keys[i].alpha;if(a>='a'&&a<='j')c=extra[a-'a'];}
            if(typing_mode==1&&!symbol_mode&&c>='a'&&c<='z') c-=32;
            insert_char(c);break;
        }
}
static void activate_menu(uint8_t action){
    notice[0]=0;
    if(!menu_available(action)){note(menu_from_edit?"Close editor first":"Connect Pi to use this option");return;}
            switch(action){
                case MENU_SSH:incoming_text[0]=0;doc_scroll=0;term_reset(&term);term_modern=false;wipe_terminal_input();screen=SCREEN_TERMINAL;term.pending=TERM_START;break;
                case MENU_EXIT:exiting=true;break;
                case MENU_INFO:screen=SCREEN_INFO;break;
                case MENU_WIFI:get_tools(TK_WIFI,0);break;
                case MENU_STORAGE:memset(storage_mib,0,sizeof storage_mib);get_tools(TK_STORAGE_SUMMARY,0);break;
                case MENU_BLUETOOTH:app_origin=TK_BLUETOOTH;get_tools(TK_BLUETOOTH,0);break;
                case MENU_SEARCH:open_edit();tool_edit=TE_SEARCH;break;
                case MENU_FAVORITES:
                    if(menu_from_edit){if(input_len)tool_act(TA_FAV_SAVE,input,input_len,JOB_TOOL);else note("Type a draft first");}
                    else get_tools(TK_FAVORITES,0);
                    break;
                case MENU_GALLERY:get_tools(TK_GALLERY,0);break;
                case MENU_PROVIDER:get_tools(TK_PROVIDERS,0);break;
                case MENU_INSTRUCTIONS:get_tools(TK_INSTRUCTIONS,0);break;
                case MENU_DASHBOARD:get_tools(TK_DASHBOARD,0);break;
                case MENU_ROLLBACK:tool_kind=TK_ROLLBACK;tool_confirm=0;screen=SCREEN_TOOLS;break;
                case MENU_SYSTEM:system_home=false;screen=SCREEN_SYSTEM;system_loaded=false;request_system();break;
                case MENU_POWER:power_home=false;screen=SCREEN_POWER;power_choice=0;break;
                case MENU_DISPLAY:look_draft=look;display_row=0;screen=SCREEN_DISPLAY;break;
                case MENU_SETUP:setup_confirm=0;screen=SCREEN_SETUP_CONFIRM;break;
                case MENU_SAVED:
                    if(!photo_attached){list_focus_id=0;moving=false;move_job=MOVE_IDLE;list_refresh=false;go_list(0);}
                    else note("Discard attached photo first");
                    break;
                case MENU_NEW:
                    if(photo_attached){note("Discard attached photo first");break;}
                    if(begin(P_NEW_CHAT,NULL,0,modern?JOB_PAGE:JOB_OTHER)){count=0;scroll=0;follow=true;screen=SCREEN_CHAT;menu_from_edit=false;}
                    break;
                case MENU_AI:draft=prefs;pref_row=0;screen=SCREEN_PREF;break;
                case MENU_THEME:look_draft=look;sync_pending=0;screen=SCREEN_THEME;break;
                case MENU_TOKEN:draft=prefs;screen=SCREEN_TOKEN;break;
                case MENU_USAGE:usage_loaded=false;if(begin(P_USAGE_GET,NULL,0,JOB_USAGE))screen=SCREEN_USAGE;break;
                case MENU_UPDATE:rollback_request=false;update_auto_blocked=false;update_wait_restart=false;check_update(true);break;
                case MENU_GUIDE:help_from_home=false;help_category=255;help_selection=help_top=0;screen=SCREEN_HELP;break;
                case MENU_LATEST:doc_scroll=0;screen=SCREEN_RELEASE_NOTES;break;
                default:break;
            }
}

static void press(kb_lkey_t key) {
    dirty=true;
    if(auto_restart)return;
    if((screen==SCREEN_CHAT||screen==SCREEN_HOME)&&offered_version){
        if(!offer_key_ready)return;
        if(key==kb_KeyLeft)offer_select=false;
        else if(key==kb_KeyRight)offer_select=true;
        else if(key==kb_KeyClear||key==kb_KeyEnter){
            bool install=key==kb_KeyEnter&&offer_select;
            uint32_t v=offered_version;
            offered_version=0;
            // Remember dismissals AND attempted releases. If the user boots
            // the older slot after an unsuccessful upgrade, it stays usable.
            if(v>deferred_version)deferred_version=v;
            ti_SetGCBehavior(theme_before_gc,theme_after_gc);
            bool saved=update_deferred_save(deferred_version);
            ti_SetGCBehavior(NULL,NULL);
            if(install)open_updater(false);
            else note(saved?"Update dismissed. MODE to update later.":"Dismissed for this session. MODE to update later.");
        }
        return;
    }
    if(screen==SCREEN_HOME||screen==SCREEN_AI_HOME||screen==SCREEN_SETTINGS){
        if(job!=JOB_NONE)return;
        uint8_t h=hub_index(),*tile=&hub_tiles[h];
        uint8_t total=h?6:8,cols=h?2:4;
        if(key==kb_KeyLeft)*tile=(*tile+total-1)%total;
        else if(key==kb_KeyRight)*tile=(*tile+1)%total;
        else if(key==kb_KeyUp)*tile=(*tile+total-cols)%total;
        else if(key==kb_KeyDown)*tile=(*tile+cols)%total;
        else if(key==kb_KeyClear){if(h)screen=SCREEN_HOME;else exiting=true;}
        else if(key==kb_KeyMode){screen=SCREEN_SETTINGS;menu_from_edit=false;}
        else if(key==kb_KeyEnter){
            uint8_t i=*tile;notice[0]=0;menu_from_edit=false;
            if(h==2){
                if(i==4){menu_group=G_DIRECT;menu_parent=SCREEN_SETTINGS;activate_menu(MENU_STORAGE);}
                else if(i==5){menu_group=G_DIRECT;menu_parent=SCREEN_SETTINGS;activate_menu(MENU_SYSTEM);}
                else open_group(i,SCREEN_SETTINGS);
            }
            else if(h==1){
                if(i==0){screen=SCREEN_CHAT;standalone_camera=false;}
                else if(i==3)open_group(G_TOOLS,SCREEN_AI_HOME);
                else if(i==4)open_group(G_AI,SCREEN_AI_HOME);
                else {
                    if(!pi_seen){note("Connect your Pi first");return;}
                    menu_group=G_DIRECT;menu_parent=SCREEN_AI_HOME;
                    activate_menu(i==1?MENU_NEW:i==2?MENU_SAVED:MENU_USAGE);
                }
            }else if(i==0)screen=SCREEN_AI_HOME;
            else if(i==5)screen=SCREEN_SETTINGS;
            else if(i==4){help_from_home=true;help_category=255;help_selection=help_top=0;screen=SCREEN_HELP;}
            else if(i==7)exiting=true;
            else if(!pi_seen)note("Connect your Pi first");
            else if(i==2){get_tools(TK_MY_APPS,0);}
            else if(i==3){get_tools(TK_STORE,0);}
            else if(i==6){if(power_capable){power_home=true;screen=SCREEN_POWER;power_choice=0;}else note("Power unavailable");}
            else if(!platform_capable)note("Update Pi software first");
            else if(i==1){standalone_camera=true;saved_photo_view=photo_attached=false;screen=SCREEN_LIVE;live_valid=live_exit=live_shutter=false;last_live=clock()-CLOCKS_PER_SEC;}
        }
        return;
    }
    if(screen==SCREEN_TERMINAL){
        // Key presses are local; a background poll never blocks the editor.
        if(term.editing){
            if(key==kb_KeyEnter){term_enter(&term);term.follow=true;}
            else if(key==kb_KeyClear){term_cancel(&term);wipe_terminal_input();}
            else if(key==kb_KeyMode){if(!term.secret||!term_modern)term.mask=!term.mask;}
            else edit_key(key);
        }else if(key==kb_KeyClear){
            wipe_terminal_input();term_cancel(&term);
            if(pi_seen&&(term.alive||job==JOB_TERMINAL))term.pending=TERM_CLOSE;
            else if(pi_seen&&term.inflight==TERM_IDLE)term.pending=TERM_CLOSE;
            else {incoming_text[0]=0;screen=SCREEN_MENU;}
        }else if(key==kb_KeyEnter){
            if(term_enter(&term)){wipe_terminal_input();tool_edit=TE_TERMINAL;rename_id=edit_id=0;notice[0]=0;}
        }else if(key==kb_Key2nd&&term.alive&&term.pending==TERM_IDLE)term.pending=TERM_INTERRUPT;
        else if(key==kb_KeyUp||key==kb_KeyDown){
            uint16_t max=document_max_scroll(incoming_text,char_width);
            doc_scroll=document_move(doc_scroll,key==kb_KeyUp?-1:1,max);
            term.follow=doc_scroll==max;
        }
        return;
    }
    if(screen==SCREEN_CHAT) {
        notice[0]=0;
        if(selecting) {
            if(key==kb_KeyClear||key==kb_Key2nd){selecting=false;return;}
            if(key==kb_KeyUp&&selected_message)selected_message--;
            else if(key==kb_KeyDown&&selected_message+1<count)selected_message++;
            else if(key==kb_KeyEnter&&job==JOB_NONE){choose_message();return;}
            else if(key==kb_KeyRight&&job==JOB_NONE&&selected_message<count&&messages[selected_message].photo){
                uint8_t b[4];put32(b,messages[selected_message].id);
                if(begin(P_SAVED_PHOTO,b,4,JOB_CAPTURE)){saved_photo_view=true;selecting=false;}
                return;
            }
            scroll_selected();return;
        }
        if(key==kb_Key2nd&&modern&&count&&job==JOB_NONE){selecting=true;selected_message=count-1;scroll_selected();}
        else if(key==kb_KeyLeft) selection=0;
        else if(key==kb_KeyRight) selection=1;
        else if(key==kb_KeyUp) {
            if(modern&&page_more&&scroll==0&&job==JOB_NONE&&page_num<65535)go_page(page_num+1);
            else {follow=false;scroll-=28;clamp_scroll();}
        } else if(key==kb_KeyDown) {
            if(modern&&page_num>0&&scroll>=max_scroll()&&job==JOB_NONE)go_page(page_num-1);
            else {scroll+=28;clamp_scroll();follow=scroll>=max_scroll();}
        }
        else if(key==kb_KeyMode&&job==JOB_NONE) {menu_from_edit=false;open_group(G_CHAT,SCREEN_CHAT);}
        else if(key==kb_KeyClear) {
            if(job!=JOB_NONE) {
                if(queue_packet(P_CANCEL,active_id,NULL,0)) job_failure("Cancelled");
                else note("USB busy - press CLEAR again");
            } else if(photo_attached) drop_photo();
            else {screen=SCREEN_AI_HOME;menu_from_edit=false;}
        } else if(key==kb_KeyEnter&&job==JOB_NONE) {
            if(selection==0) {
                if(modern&&!camera_allowed())note("Select a vision model for camera");
                else if(!ai_ready) note("AI offline - MODE for setup");
                else if(modern){standalone_camera=false;saved_photo_view=false;photo_attached=false;screen=SCREEN_LIVE;live_valid=live_exit=live_shutter=false;last_live=clock()-CLOCKS_PER_SEC;}
                else if(begin(P_CAPTURE,NULL,0,JOB_CAPTURE)){saved_photo_view=false;photo_attached=false;preview_received=0;}
            } else if(ai_ready) open_edit();
            else note("AI offline - MODE for setup");
        }
    } else if(screen==SCREEN_MENU) {
        if(job==JOB_TOOL)return;
        if(key==kb_KeyUp&&menu_select)menu_select--;
        else if(key==kb_KeyDown&&menu_select+1<menu_count())menu_select++;
        else if(key==kb_KeyClear||key==kb_KeyMode){screen=menu_from_edit?SCREEN_EDIT:menu_parent;menu_from_edit=false;notice[0]=0;}
        else if(key==kb_KeyEnter&&job==JOB_NONE) {
            notice[0]=0;
            if(menu_select<menu_count())activate_menu(groups[menu_group][menu_select]);
        }
    } else if(screen==SCREEN_TOOLS){
        if(job!=JOB_NONE)return;
        if(tool_kind==TK_STORAGE_SUMMARY){
            if(key==kb_KeyEnter)get_tools(TK_STORAGE,0);
            else if(key==kb_KeyClear||key==kb_KeyMode)screen=SCREEN_SETTINGS;
            return;
        }
        if((tool_kind==TK_GAME||tool_kind==TK_BLUETOOTH)&&(app_mode==2||app_mode==4)){
            if(key==kb_KeyClear||key==kb_KeyMode){
                if(app_mode==4&&app_nested){tool_act(TA_NATIVE_BACK,NULL,0,JOB_TOOL);return;}
                if(tool_kind==TK_BLUETOOTH)screen=menu_leaf_back();else get_tools(app_origin,0);return;
            }
            if(music_active&&key==kb_Key2nd){tool_act(TA_APP_REFRESH,NULL,0,JOB_TOOL);return;}
            if(app_entry){if(key==kb_KeyEnter){open_edit();tool_edit=TE_APP;}return;}
            if(key==kb_KeyUp&&tool_selection)tool_selection--;
            else if(key==kb_KeyDown&&tool_selection+1<tool_count)tool_selection++;
            else if(key==kb_KeyEnter&&tool_selection<tool_count)tool_act(TA_APP_SELECT,&tool_selection,1,JOB_TOOL);
            return;
        }
        if(tool_kind==TK_APP_DETAIL||tool_kind==TK_GAME){
            uint8_t b[4];put32(b,app_id);
            if(tool_confirm){
                if(key==kb_KeyClear)tool_confirm=0;
                else if(key==kb_KeyDel)tool_confirm=tool_confirm==1?2:1;
                else if(key==kb_KeyEnter){uint8_t a=tool_confirm==2?TA_APP_REMOVE_DATA:TA_APP_REMOVE;tool_confirm=0;tool_act(a,b,4,JOB_TOOL);}
                return;
            }
            if(key==kb_KeyClear||key==kb_KeyMode){get_tools(app_origin,0);return;}
            if(tool_kind==TK_GAME){
                uint8_t direction=key==kb_KeyUp?0:key==kb_KeyDown?1:key==kb_KeyLeft?2:key==kb_KeyRight?3:255;
                if(direction<4)tool_act(TA_APP_MOVE,&direction,1,JOB_TOOL);
            }else if(key==kb_KeyEnter){
                if(app_installed==1){
                    if(tool_act(TA_APP_RUN,b,4,JOB_TOOL)){tool_kind=TK_GAME;app_valid=false;app_mode=0;tool_text[0]=0;}
                }else tool_act(TA_APP_INSTALL,b,4,JOB_TOOL);
            }else if(key==kb_KeyDel&&app_installed)tool_confirm=1;
            return;
        }
        if(tool_kind>=TK_STORE){
            if(key==kb_KeyClear||key==kb_KeyMode){if(tool_kind==TK_STORAGE)get_tools(TK_STORAGE_SUMMARY,0);else screen=SCREEN_HOME;return;}
            if(key==kb_Key2nd){if(tool_kind==TK_UPDATES)tool_act(TA_APP_UPDATE_ALL,NULL,0,JOB_TOOL);else if(tool_kind!=TK_STORAGE)get_tools(tool_kind==TK_MY_APPS?TK_STORE:TK_MY_APPS,0);return;}
            if(key==kb_KeyAlpha&&tool_kind!=TK_MY_APPS){get_tools(tool_kind==TK_STORAGE?TK_STORAGE_SUMMARY:tool_kind==TK_UPDATES?TK_STORE:tool_kind==TK_STORE?TK_POPULAR:tool_kind==TK_POPULAR?TK_RATED:tool_kind==TK_RATED?TK_NEWEST:tool_kind==TK_NEWEST?TK_VERIFIED:TK_UPDATES,0);return;}
            if((key==kb_KeyEnter||(key==kb_KeyAlpha&&tool_kind==TK_MY_APPS))&&tool_selection<tool_count){
                uint8_t b[4];app_id=tool_rows[tool_selection].id;put32(b,app_id);
                bool direct=tool_kind==TK_MY_APPS&&key==kb_KeyEnter;
                if(tool_act(direct?TA_APP_RUN:TA_APP_DETAIL,b,4,JOB_TOOL)){
                    app_origin=tool_kind;app_installed=tool_rows[tool_selection].aux<=2?(uint8_t)tool_rows[tool_selection].aux:0;tool_kind=direct?TK_GAME:TK_APP_DETAIL;app_valid=false;app_mode=0;snprintf(native_title,sizeof native_title,"%s",tool_rows[tool_selection].title);tool_text[0]=0;
                }
                return;
            }
        }
        if(tool_confirm){
            if(key==kb_KeyClear){tool_confirm=0;return;}
            if(key==kb_KeyEnter){
                tool_confirm=0;
                if(tool_kind==TK_ROLLBACK){
                    if(begin(P_ROLLBACK,NULL,0,JOB_UPDATE)){
                        rollback_request=true;update_flow=true;update_manual=true;update_probe=false;screen=SCREEN_UPDATE;
                    }
                }else{
                    uint8_t b[4];put32(b,tool_rows[tool_selection].id);
                    tool_act(tool_kind==TK_FAVORITES?TA_FAV_DELETE:TA_CONNECT,b,4,JOB_TOOL);
                }
            }
            return;
        }
        if(key==kb_KeyClear||key==kb_KeyMode){tool_text[0]=0;screen=SCREEN_MENU;notice[0]=0;return;}
        if(tool_kind==TK_DASHBOARD){if(key==kb_Key2nd)tool_act(TA_DASHBOARD_CLOSE,NULL,0,JOB_TOOL);return;}
        if(tool_kind==TK_ROLLBACK){if(key==kb_KeyEnter)tool_confirm=1;return;}
        if(key==kb_KeyUp&&tool_selection)tool_selection--;
        else if(key==kb_KeyDown&&tool_selection+1<tool_count)tool_selection++;
        else if(key==kb_KeyLeft&&tool_page)get_tools(tool_kind,tool_page-1);
        else if(key==kb_KeyRight&&tool_more&&tool_page<65535)get_tools(tool_kind,tool_page+1);
        else if(key==kb_KeyAlpha&&(tool_kind==TK_WIFI||tool_kind==TK_SAVED_WIFI))get_tools(tool_kind==TK_WIFI?TK_SAVED_WIFI:TK_WIFI,0);
        else if(key==kb_Key2nd&&tool_kind==TK_WIFI)get_tools(TK_WIFI,0);
        else if(key==kb_Key2nd&&tool_kind==TK_FAVORITES){open_edit();tool_edit=TE_FAVORITE;}
        else if(key==kb_KeyAlpha&&tool_kind==TK_SEARCH){open_edit();tool_edit=TE_SEARCH;}
        else if(key==kb_KeyDel&&tool_count&&tool_kind==TK_FAVORITES)tool_confirm=1;
        else if(key==kb_KeyEnter&&tool_selection<tool_count){
            uint32_t id=tool_rows[tool_selection].id;uint8_t b[8];put32(b,id);
            if(tool_kind==TK_SEARCH)open_chat(id);
            else if(tool_kind==TK_SAVED_WIFI)tool_confirm=1;
            else if(tool_kind==TK_FAVORITES)tool_act(TA_FAV_GET,b,4,JOB_TOOL);
            else if(tool_kind==TK_PROVIDERS){b[0]=(uint8_t)id;tool_act(TA_PROVIDER,b,1,JOB_TOOL);}
            else if(tool_kind==TK_GALLERY){put32(b+4,tool_rows[tool_selection].aux);if(tool_act(TA_PHOTO,b,8,JOB_CAPTURE)){saved_photo_view=gallery_preview=true;}}
        }
    } else if(screen==SCREEN_SETUP_CONFIRM) {
        if(key==kb_KeyClear||key==kb_KeyMode){screen=SCREEN_MENU;notice[0]=0;}
        else if(key==kb_KeyLeft||key==kb_KeyRight)setup_confirm^=1;
        else if(key==kb_KeyEnter){
            if(!setup_confirm){screen=SCREEN_MENU;notice[0]=0;}
            else if(begin(P_SETUP,NULL,0,JOB_OTHER)){screen=SCREEN_INFO;note("Starting setup");}
        }
    } else if(screen==SCREEN_THEME){
        if(job==JOB_LOOK)return;
        uint8_t i=look_draft.active;
        if(key==kb_KeyClear||key==kb_KeyMode){look_draft=look;screen=SCREEN_MENU;palette();notice[0]=0;}
        else if(key==kb_KeyEnter)commit_look();
        else if(key==kb_KeyLeft||key==kb_KeyRight){
            do{i=(i+LOOK_COUNT+(key==kb_KeyRight?1:-1))%LOOK_COUNT;}while(!look_name(&look_draft,i)[0]);
            look_draft.active=i;palette();notice[0]=0;
        }else if(key==kb_Key2nd){
            if(i<THEME_COUNT){
                uint8_t j=0;while(j<CUSTOM_COUNT&&look_draft.custom[j].name[0])j++;
                if(j==CUSTOM_COUNT){note("Select a custom theme to edit");return;}
                uint8_t rgb[14][3];look_colors(&look_draft,i,rgb);
                custom_t *c=&look_draft.custom[j];snprintf(c->name,sizeof c->name,"Custom %u",j+1);
                for(uint8_t k=0;k<7;k++)memcpy(c->rgb[k],rgb[look_indices[k]],3);
                look_draft.active=THEME_COUNT+j;
            }
            look_row=look_channel=0;screen=SCREEN_COLOR;notice[0]=0;palette();
        }else if(key==kb_KeyAlpha&&i>=THEME_COUNT){
            if(menu_from_edit){note("Close message editor before renaming");return;}
            open_edit();tool_edit=TE_THEME_NAME;strcpy(input,look_name(&look_draft,i));input_len=cursor=strlen(input);
        }else if(key==kb_KeyDel&&i>=THEME_COUNT){
            if(sync_pending!=3){sync_pending=3;note("DEL again to remove this theme");return;}
            memset(&look_draft.custom[i-THEME_COUNT],0,sizeof(custom_t));look_draft.active=0;commit_look();sync_pending=0;
        }else if(key==kb_KeyAdd||key==kb_KeySub){
            uint8_t direction=key==kb_KeyAdd?1:2;
            if(!look_capable||!pi_seen){note("Connect updated Pi first");return;}
            if(sync_pending!=direction){sync_pending=direction;note(direction==1?"Press + again to replace Pi themes":"Press - again to replace local themes");return;}
            uint8_t b[LOOK_SIZE];look_encode(&look,b);
            if(begin(direction==1?P_LOOK_SET:P_LOOK_GET,b,direction==1?sizeof b:0,JOB_LOOK))note("Syncing appearance...");
            return;
        }
        sync_pending=0;
    }else if(screen==SCREEN_COLOR){
        custom_t *c=&look_draft.custom[look_draft.active-THEME_COUNT];
        if(key==kb_KeyClear||key==kb_KeyMode){look_draft=look;screen=SCREEN_THEME;notice[0]=0;}
        else if(key==kb_KeyUp||key==kb_KeyDown)look_row=(look_row+7+(key==kb_KeyDown?1:-1))%7;
        else if(key==kb_Key2nd)look_channel=(look_channel+1)%3;
        else if(key==kb_KeyLeft||key==kb_KeyRight){
            int v=c->rgb[look_row][look_channel]+(key==kb_KeyRight?17:-17);
            c->rgb[look_row][look_channel]=v<0?0:v>255?255:v;notice[0]=0;
            if(!look_readable(c))note("Preview paused: low contrast");
        }else if(key==kb_KeyEnter){
            if(!look_readable(c)){note("Text needs more contrast");return;}
            if(commit_look())screen=SCREEN_THEME;
        }
        palette();
    }else if(screen==SCREEN_DISPLAY){
        if(key==kb_KeyClear||key==kb_KeyMode){screen=SCREEN_MENU;notice[0]=0;}
        else if(key==kb_KeyUp||key==kb_KeyDown)display_row=(display_row+6+(key==kb_KeyDown?1:-1))%6;
        else if(key==kb_KeyLeft||key==kb_KeyRight){
            uint8_t *v=(uint8_t*)&look_draft+1+display_row,n=display_row<3?3:2;
            *v=(*v+n+(key==kb_KeyRight?1:-1))%n;notice[0]=0;
        }else if(key==kb_Key2nd){look_draft.font=look_draft.spacing=look_draft.scrollbar=look_draft.animation=1;look_draft.shape=look_draft.full=0;notice[0]=0;}
        else if(key==kb_KeyEnter)commit_look();
    } else if(screen==SCREEN_SYSTEM) {
        if(key==kb_KeyClear||key==kb_KeyMode){screen=system_home?SCREEN_HOME:menu_leaf_back();notice[0]=0;}
        else if(key==kb_KeyEnter&&job==JOB_NONE)request_system();
    } else if(screen==SCREEN_POWER) {
        if(key==kb_KeyClear||key==kb_KeyMode){screen=power_home?SCREEN_HOME:SCREEN_MENU;notice[0]=0;}
        else if(key==kb_KeyUp&&power_choice)power_choice--;
        else if(key==kb_KeyDown&&power_choice<2)power_choice++;
        else if(key==kb_KeyEnter&&job==JOB_NONE){
            if(power_choice==2)screen=power_home?SCREEN_HOME:SCREEN_MENU;
            else {power_confirm=0;screen=SCREEN_POWER_CONFIRM;notice[0]=0;}
        }
    } else if(screen==SCREEN_POWER_CONFIRM) {
        if(job==JOB_POWER)return;
        if(key==kb_KeyClear||key==kb_KeyMode){screen=SCREEN_POWER;notice[0]=0;}
        else if(key==kb_KeyLeft||key==kb_KeyRight)power_confirm^=1;
        else if(key==kb_KeyEnter){
            if(!power_confirm){screen=SCREEN_POWER;notice[0]=0;}
            else if(!power_capable)note("Pi is not connected or needs update");
            else if(photo_attached)note("Discard attached photo first");
            else if(update_activity)note("Update in progress. Do not power off.");
            else {uint8_t action=power_choice;begin(P_POWER,&action,1,JOB_POWER);}
        }
    } else if(screen==SCREEN_POWER_RESULT) {
        if(key==kb_KeyClear||key==kb_KeyMode||key==kb_KeyEnter){screen=SCREEN_HOME;notice[0]=0;}
    } else if(screen==SCREEN_HELP){
        uint8_t total=help_category==255?guide_category_count():guide_category_size(help_category);
        if(key==kb_KeyUp&&help_selection)help_selection--;
        else if(key==kb_KeyDown&&help_selection+1<total)help_selection++;
        else if(key==kb_KeyEnter&&help_selection<total){
            if(help_category==255){help_category=help_selection;help_selection=help_top=0;}
            else{guide_topic=guide_category_topic(help_category,help_selection);doc_scroll=0;screen=SCREEN_GUIDE;}
        }else if(key==kb_KeyClear||key==kb_KeyMode){
            if(help_category!=255){help_selection=help_category;help_category=255;help_top=0;}
            else screen=help_from_home?SCREEN_HOME:SCREEN_MENU;
        }
    } else if(screen==SCREEN_GUIDE||screen==SCREEN_RELEASE_NOTES) {
        if(key==kb_KeyClear||key==kb_KeyMode){screen=screen==SCREEN_GUIDE?SCREEN_HELP:menu_leaf_back();doc_scroll=0;}
        else if(key==kb_KeyUp||key==kb_KeyDown){
            doc_scroll=document_move(doc_scroll,key==kb_KeyUp?-1:1,document_max_scroll(document_body(),char_width));
        }
    } else if(screen==SCREEN_UPDATE) {
        if(key==kb_KeyClear||(key==kb_KeyEnter&&job==JOB_NONE&&!update_wait_restart)){
            if(job==JOB_UPDATE){
                if(queue_packet(P_CANCEL,active_id,NULL,0))job_failure("Update cancelled. Previous slot retained.");
            }else{
                update_wait_restart=false;update_auto_blocked=true;screen=update_manual||rollback_request?menu_leaf_back():SCREEN_HOME;
            }
        }
    } else if(screen==SCREEN_PREF) {
        if(job!=JOB_NONE)return;
        notice[0]=0;
        if(key==kb_KeyClear||key==kb_KeyMode)screen=menu_leaf_back();
        else if(key==kb_KeyUp&&pref_row)pref_row--;
        else if(key==kb_KeyDown&&pref_row<3)pref_row++;
        else if(key==kb_Key2nd)draft=(preference_t){0,1,1,1024};
        else if(key==kb_KeyEnter)save_pref();
        else if(key==kb_KeyLeft||key==kb_KeyRight) {
            int d=key==kb_KeyRight?1:-1;
            if(pref_row==0){draft.model=draft.model==0?1:0;if(draft.model==0&&draft.effort==0)draft.effort=1;}
            else if(pref_row==1&&draft.model!=2) {int v=draft.effort+d;int min=draft.model==1?0:1;if(v>=min&&v<=3)draft.effort=v;}
            else if(pref_row==2){int v=draft.length+d;if(v>=0&&v<=2)draft.length=v;}
            else {for(uint8_t i=0;i<6;i++)if(token_steps[i]==draft.limit){int v=i+d;if(v>=0&&v<6)draft.limit=token_steps[v];break;}}
        }
    } else if(screen==SCREEN_TOKEN) {
        if(job!=JOB_NONE)return;
        notice[0]=0;
        if(key==kb_KeyClear||key==kb_KeyMode)screen=menu_leaf_back();
        else if(key==kb_KeyEnter)save_pref();
        else if(key==kb_Key2nd)draft.limit=1024;
        else if(key==kb_KeyLeft||key==kb_KeyRight){
            int d=key==kb_KeyRight?1:-1;
            for(uint8_t i=0;i<6;i++)if(token_steps[i]==draft.limit){int v=i+d;if(v>=0&&v<6)draft.limit=token_steps[v];break;}
        }
    } else if(screen==SCREEN_LIST) {
        if(job!=JOB_NONE)return;
        if(list_refresh){
            if(key==kb_KeyClear||key==kb_KeyMode){list_refresh=false;list_focus_id=0;screen=SCREEN_AI_HOME;}
            return;
        }
        if(moving) {
            if(key==kb_KeyClear||key==kb_KeyMode){cancel_move();return;}
            if(key==kb_Key2nd){request_move(move_index,true);return;}
            if(key==kb_KeyUp&&move_index>0)request_move(move_index-1,false);
            else if(key==kb_KeyDown&&(list_select<list_count||list_more))request_move(move_index+1,false);
            return;
        }
        if(confirm_delete) {
            if(key==kb_KeyClear)confirm_delete=false;
            else if(key==kb_KeyEnter&&list_select&&list_select<=list_count) {
                uint8_t b[4];put32(b,chat_rows[list_select-1].id);
                if(begin(P_CHAT_DELETE,b,4,JOB_OTHER)){confirm_delete=false;list_refresh=true;list_page=0;page_ready=false;}
            }
            return;
        }
        if(key==kb_KeyUp&&list_select)list_select--;
        else if(key==kb_KeyDown&&list_select<list_count)list_select++;
        else if(key==kb_KeyLeft&&list_page)go_list(list_page-1);
        else if(key==kb_KeyRight&&list_more&&list_page<65535)go_list(list_page+1);
        else if(key==kb_KeyClear||key==kb_KeyMode){screen=SCREEN_AI_HOME;}
        else if(key==kb_KeyDel&&list_select)confirm_delete=true;
        else if(key==kb_KeyAlpha&&list_select){open_edit();rename_id=chat_rows[list_select-1].id;strcpy(input,chat_rows[list_select-1].title);cursor=input_len=strlen(input);}
        else if(key==kb_Key2nd&&list_select){
            if(!move_capable){note("Update Pi software to move conversations");return;}
            moving=true;move_id=chat_rows[list_select-1].id;
            move_origin=move_index=(uint32_t)list_page*6+list_select-1;
            move_job=MOVE_IDLE;notice[0]=0;
        }
        else if(key==kb_KeyEnter) {
            if(list_select)open_chat(chat_rows[list_select-1].id);
            else if(begin(P_NEW_CHAT,NULL,0,JOB_PAGE)){screen=SCREEN_CHAT;page_ready=false;}
        }
    } else if(screen==SCREEN_USAGE) {
        if(key==kb_KeyClear||key==kb_KeyMode)screen=menu_leaf_back();
        else if(key==kb_KeyEnter&&job==JOB_NONE)begin(P_USAGE_GET,NULL,0,JOB_USAGE);
    } else if(screen==SCREEN_INFO) {
        if(key==kb_KeyClear||key==kb_KeyMode||key==kb_KeyEnter)screen=menu_leaf_back();
    } else if(screen==SCREEN_LIVE) {
        if(key==kb_KeyClear){
            if(job==JOB_CAPTURE&&queue_packet(P_CANCEL,active_id,NULL,0)){job_failure("Capture cancelled");}
            else {live_exit=true;live_shutter=false;}
        }
        else if(key==kb_KeyEnter&&!live_exit&&!live_shutter&&job!=JOB_CAPTURE)live_shutter=true;
        else if(key==kb_KeyLeft||key==kb_KeyRight)live_zoom=!live_zoom;
        else if(camera_capable&&key==kb_Key2nd)live_fast=!live_fast;
        else if(camera_capable&&(key==kb_KeyUp||key==kb_KeyDown))live_magnify=key==kb_KeyUp;
    } else if(screen==SCREEN_PREVIEW) {
        if(saved_photo_view){if(key==kb_KeyClear||key==kb_KeyEnter){saved_photo_view=false;screen=gallery_preview?SCREEN_TOOLS:SCREEN_CHAT;gallery_preview=false;}return;}
        if(key==kb_KeyLeft&&preview_select)preview_select--;
        else if(key==kb_KeyRight&&preview_select<2)preview_select++;
        else if(key==kb_KeyClear){drop_photo();screen=standalone_camera?SCREEN_HOME:SCREEN_CHAT;}
        else if(key==kb_KeyEnter) {
            if(preview_select==0){
                if(modern){screen=SCREEN_LIVE;live_valid=live_exit=live_shutter=false;last_live=clock()-CLOCKS_PER_SEC;}
                else if(begin(P_CAPTURE,NULL,0,JOB_CAPTURE))screen=SCREEN_CHAT;
            } else if(preview_select==1){if(!camera_allowed()){note("Select a vision model in settings");return;}photo_attached=true;selection=1;standalone_camera=false;open_edit();}
            else {drop_photo();screen=standalone_camera?SCREEN_HOME:SCREEN_CHAT;}
        }
    } else if(screen==SCREEN_EDIT) {
        if(job==JOB_RENAME||job==JOB_TOOL)return;
        if(key==kb_KeyEnter) send_input();
        else if(key==kb_KeyClear){if(photo_attached&&tool_edit!=TE_APP) drop_photo();screen=tool_edit==TE_APP?SCREEN_TOOLS:tool_edit==TE_THEME_NAME?SCREEN_THEME:tool_edit?SCREEN_MENU:rename_id?SCREEN_LIST:SCREEN_CHAT;tool_edit=0;rename_id=edit_id=0;edit_photo=false;}
        else if(key==kb_KeyMode&&!rename_id&&!edit_id&&!tool_edit){menu_from_edit=true;open_group(G_EDIT,SCREEN_EDIT);}
        else edit_key(key);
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
static void wait_exit_key(void){
    while(read_key()){}
    while(!read_key()){}
    while(read_key()){}
}
int main(void) {
    #if PI84_SLOT == 0
    slot_record installed;
    if(slot_read(0,&installed)&&installed.version==PI84_VERSION&&slot_check(0,&installed)){
        /* Only delete the reserved legacy backup after the new program
           successfully launches and validates its own archive marker. */
        ti_DeleteVar(slot_program(1),OS_TYPE_PROT_PRGM);
        slot_invalidate(1);
    }
    #endif
    deferred_version=update_deferred_load();
    if(updater_skip_auto())update_auto_blocked=true;
    if(slot_receipt_read(&receipt_state,&receipt_slot,&receipt_version)){
        if(receipt_version>PI84_VERSION&&receipt_state!=UP_COMMITTED){
            // Defer this failed version rather than all future releases.
            if(receipt_version>deferred_version)deferred_version=receipt_version;
            note("Previous update incomplete. MODE to retry.");
        }else if(receipt_version==PI84_VERSION&&receipt_slot==PI84_SLOT){
            note("Pi84 update running successfully.");
        }
    }
    look_load(&look);look_draft=look;apply_display();graphics_start();
    usb_error_t err=usb_Init(usb_event,NULL,srl_GetCDCStandardDescriptors(),USB_DEFAULT_INIT_FLAGS);
    if(err!=USB_SUCCESS) {strcpy(status,"USB ERROR");note("USB init failed - relaunch");}
    kb_lkey_t previous=0;clock_t repeat=clock();bool repeating=false;
    // Ignore the Enter key used to launch the program.
    last_input=clock();
    while(read_key()) {last_input=clock();if(err==USB_SUCCESS) service_usb();}
    while(!exiting) {
        kb_lkey_t key=read_key();
        if(key)last_input=clock();
        if(err==USB_SUCCESS) service_usb();
        if(offered_version&&!key)offer_key_ready=true;
        if(key!=previous) {if(key) press(key);previous=key;repeat=clock();repeating=false;}
        else if(key&&(key==kb_KeyUp||key==kb_KeyDown||key==kb_KeyLeft||key==kb_KeyRight||(key==kb_KeyDel&&screen!=SCREEN_THEME))
                &&elapsed(repeat,repeating?80:350)) {press(key);repeat=clock();repeating=true;}
        if(!key&&!previous&&screen==SCREEN_TOOLS&&tool_kind==TK_GAME&&music_active&&music_poll&&job==JOB_NONE&&elapsed(music_last_poll,5000)){
            music_last_poll=clock();tool_act(TA_APP_REFRESH,NULL,0,JOB_TOOL);
        }
        if(look.animation&&screen==SCREEN_CHAT&&job==JOB_CHAT&&count&&!messages[count-1].len&&elapsed(last_draw,400)){anim_frame=(anim_frame+1)%3;dirty=true;}
        if(dirty && !(screen==SCREEN_LIVE&&(job==JOB_LIVE||job==JOB_CAPTURE)&&preview_started&&preview_received<=preview_expected)
            &&elapsed(last_draw,screen==SCREEN_LIVE?30:45)) draw();
    }
    if(err==USB_SUCCESS) {disconnected();usb_Cleanup();}
    gfx_End();kb_Reset();
    if(launch_updater){
        os_ClrHome();printf("Opening Pi84 updater...\n");
        int result=os_RunPrgm(UPDATER_NAME,NULL,0,NULL);
        updater_clear_request();
        printf("Updater launch error: %d\nOpen P84UPD in Cesium.\nPress any key.\n",result);wait_exit_key();
    }
    return 0;
}
