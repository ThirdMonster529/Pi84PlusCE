/* Pi84's stable, standalone OTA receiver. No chat history, camera framebuffer,
 * chat editor, or AI UI is loaded while this program is running. */
#include <tice.h>
#include <fileioc.h>
#include <graphx.h>
#include <fileioc.h>
#include <keypadc.h>
#include <srldrvce.h>
#include <usbdrvce.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
#include "../../src/protocol.h"
#include "../../src/handoff.h"
#include "../../src/ui.h"
#include "receiver.h"
#include "legacy_slots.h"
#include "current_slots.h"

typedef enum { CONNECTING, CHECKING, RESTARTING, DOWNLOADING, VERIFYING, INSTALLING, RESULT, FAILED, STORED, HISTORY, CONFIRM } stage_t;
static receiver rx;
static stage_t stage=CONNECTING;
static uint8_t source, target;
static uint32_t source_version;
static bool manual=true, usb_open, seen, capability, active, exiting, install, open_old, open_stored;
static bool ack_pending;
static uint8_t recovery_mode,history_count,history_index;
static uint32_t history[10],restore_version;
static uint8_t ack[113],ack_size;
static uint16_t ack_id, request_id, tx_len, tx_pos;
static uint8_t serial_buffer[4096], tx[P_FRAME], in[512];
static parser_t parser;
static srl_device_t serial;
static usb_device_t pending;
static clock_t last_hello,last_try,last_progress,wait_since,last_draw;
static unsigned animated,bar_width;
static unsigned long free_ram;
static char status[113]="Waiting for Pi connection...";

static bool elapsed(clock_t then,unsigned long ms){
    return (uint32_t)(clock()-then)>=(uint32_t)((ms/1000UL)*CLOCKS_PER_SEC+(ms%1000UL)*CLOCKS_PER_SEC/1000UL);
}
static void message(const char *s){snprintf(status,sizeof status,"%s",s);}
static void message_bytes(const uint8_t *b,uint16_t n){
    if(n>=sizeof status)n=sizeof status-1;
    for(uint16_t i=0;i<n;i++)status[i]=b[i]>=32&&b[i]<=126?(char)b[i]:'?';
    status[n]=0;
}
static void version_text(char *out,uint32_t v){sprintf(out,"%u.%u.%u",(unsigned)(v>>16),(unsigned)(v>>8)&255,(unsigned)v&255);}
static void text(const char *s,int x,int y,uint8_t col){gfx_SetTextFGColor(col);gfx_PrintStringXY(s,x,y);}
static void box(int x,int y,int w,int h,uint8_t col){if(w>0){gfx_SetColor(col);gfx_FillRectangle(x,y,w,h);}}
static void wrapped(const char *s,int x,int y,uint8_t col){
    while(*s&&y<185){char line[39];unsigned n=0,last=0;
        while(s[n]&&n<37){if(s[n]==' ')last=n;n++;}
        if(s[n]&&last)n=last;
        memcpy(line,s,n);line[n]=0;text(line,x,y,col);s+=n;while(*s==' ')s++;y+=13;
    }
}
static void graphics(void){
    gfx_Begin();gfx_SetDrawBuffer();gfx_SetTextTransparentColor(255);gfx_SetTextBGColor(255);gfx_SetTextConfig(gfx_text_clip);
    uint16_t colors[UI_COLORS];uint8_t theme=theme_load();
    for(uint8_t i=0;i<UI_COLORS;i++)colors[i]=gfx_RGBTo1555(theme_rgb[theme][i][0],theme_rgb[theme][i][1],theme_rgb[theme][i][2]);
    gfx_SetPalette(colors,sizeof colors,0);
}
static void draw_history(void){
    gfx_FillScreen(0);box(0,0,320,27,1);text("Pi84 recovery",10,10,4);
    if(stage==CONFIRM){
        char v[16],line[44];version_text(v,restore_version);
        snprintf(line,sizeof line,"Replace P84A with v%s?",v);text(line,12,46,4);
        wrapped("The Pi keeps the recovery copy. Your current calculator program may be erased. Keep USB and power connected.",12,76,8);
        text("ENTER: confirm  CLEAR: cancel",12,219,5);
    }else{
        for(uint8_t i=0;i<history_count;i++){
            char v[16],line[40];version_text(v,history[i]);
            snprintf(line,sizeof line,"%s v%s",i==history_index?">":" ",v);
            if(i==history_index)box(8,32+16*i,304,15,10);
            text(line,14,34+16*i,4);
        }
        text("UP/DOWN select  ENTER: restore",12,211,5);
        text("CLEAR: back (first is Pi version)",12,224,5);
    }
    gfx_SwapDraw();last_draw=clock();
}
static void draw(void){
    if(stage==HISTORY||stage==CONFIRM){draw_history();return;}
    gfx_FillScreen(0);box(0,0,320,27,1);text("Pi84 updater",10,10,4);text("Dedicated",236,10,5);
    char line[64],v[16];version_text(v,source_version);
    snprintf(line,sizeof line,"Current: v%s",v);text(line,12,40,5);
    if(rx.offer.version){version_text(v,rx.offer.version);snprintf(line,sizeof line,"Target:  v%s / P84A",v);text(line,12,54,4);}
    else text("Checking for signed updates",12,54,4);
    box(12,77,296,18,10);
    bool known=rx.offer.size!=0&&(stage==DOWNLOADING||stage==VERIFYING||stage==INSTALLING||stage==FAILED||stage==STORED);
    if(known){
        unsigned width=(unsigned)((uint32_t)rx.received*292/rx.offer.size);
        if(stage==STORED||stage==VERIFYING||stage==INSTALLING)bar_width=width=292;
        if(width>292)width=292;
        if(bar_width<width){unsigned delta=width-bar_width;bar_width+=delta>8?(delta/3+1):delta;}
        else if(bar_width>width)bar_width=width;
        box(14,79,bar_width,14,6);
        if(bar_width>8&&stage==DOWNLOADING){unsigned i=animated%(bar_width+16);if(i<bar_width)box(14+i,79,(bar_width-i<8)?bar_width-i:8,14,11);}
        unsigned percent=(unsigned)((uint32_t)rx.received*100/rx.offer.size);
        snprintf(line,sizeof line,"%u / %u bytes   %u%%",(unsigned)rx.received,(unsigned)rx.offer.size,percent);text(line,12,104,4);
    }else if(stage<=RESTARTING){
        unsigned pos=animated%440;if(pos>220)pos=440-pos;
        box(14+pos,79,70,14,6);text("Waiting for verified release...",12,104,5);
    }else {text(stage==FAILED?"Update not installed":"No program transfer needed",12,104,5);}
    const char *label=stage==CONNECTING?"Connecting":stage==CHECKING?"Checking":stage==RESTARTING?"Waiting for Pi":stage==DOWNLOADING?"Downloading":stage==VERIFYING?"Verifying":stage==INSTALLING?"Installing":stage==FAILED?"Update stopped":stage==STORED?"Already installed":"Finished";
    text(label,12,123,stage==FAILED?9:stage==RESULT||stage==STORED?7:6);
    wrapped(status,12,139,4);
    if(stage<=INSTALLING){
        box(0,183,320,28,1);text("DO NOT POWER OFF",12,185,8);
        text("Power loss may corrupt Pi SD card.",12,198,4);
    }else{
        snprintf(line,sizeof line,"Updater free RAM: %lu KB",free_ram/1024);text(line,12,190,5);
    }
    box(0,211,320,29,1);
    if(stage==RESULT||stage==FAILED||stage==STORED)text("ALPHA: restore   ENTER: Pi84   CLEAR: exit",8,221,5);
    else if(stage==INSTALLING)text("Installing - keep both devices powered",10,221,8);
    else text("CLEAR: cancel   Keep USB connected",10,221,5);
    gfx_SwapDraw();animated+=6;last_draw=clock();
}
static bool send(uint8_t kind,uint16_t id,const void *b,uint16_t n){
    if(!usb_open||tx_pos!=tx_len)return false;
    tx_len=packet_encode(tx,kind,id,b,n);tx_pos=0;return tx_len!=0;
}
static void signal(uint8_t phase,uint16_t offset,const char *why){
    if(!active)return;
    ack_id=request_id;ack[0]=phase;
    if(why){size_t n=strlen(why);if(n>112)n=112;memcpy(ack+1,why,n);ack_size=(uint8_t)n+1;}
    else{ack[1]=(uint8_t)offset;ack[2]=(uint8_t)(offset>>8);ack_size=3;}
    ack_pending=true;
}
static void fail(const char *why){
    signal(3,0,why);active=false;rx_abort(&rx);stage=FAILED;message(why);
}
static void waiting(const char *why){active=false;stage=RESTARTING;last_try=clock();message(why);}
static void packet(uint8_t kind,uint16_t id,const uint8_t *data,uint16_t n){
    if(kind==P_STATUS&&!id){seen=true;return;}
    if(kind==P_UPDATE_CAPS&&!id&&n==1&&data[0]==1){capability=true;return;}
    if(!active||id!=request_id)return;
    last_progress=clock();
    if(kind==P_ERROR){message_bytes(data,n);if(strstr(status,"still finishing")||strstr(status,"restarting")){waiting("Waiting for Pi service...");return;}active=false;rx_abort(&rx);stage=FAILED;return;}
    if(kind==P_UPDATE_PROGRESS){message_bytes(data,n);return;}
    if(kind==P_UPDATE_NONE){
        if(recovery_mode==33&&n>=8&&n<=44&&!memcmp(data,"HIST",4)&&!(n%4)){
            history_count=(n-4)/4;history_index=0;
            for(uint8_t i=0;i<history_count;i++){
                const uint8_t *b=data+4+4*i;
                history[i]=(uint32_t)b[0]|((uint32_t)b[1]<<8)|((uint32_t)b[2]<<16)|((uint32_t)b[3]<<24);
                if(!history[i]||history[i]>0xffffffUL){fail("Invalid recovery list.");return;}
            }
            active=false;stage=HISTORY;return;
        }
        if(rx.created){fail("Transfer ended before verification.");return;}
        if(n==7&&!memcmp(data,"RESTART",7)){
            signal(4,0,NULL);manual=false;wait_since=clock();waiting("Pi update verified. Restarting service...");
        }else if(n==4&&!memcmp(data,"WAIT",4)){
            if(stage!=RESTARTING)wait_since=clock();waiting("Pi verifying release. Please wait...");
        }else{active=false;stage=RESULT;if(n)message_bytes(data,n);else message("Calculator is up to date with the Pi.");}
        return;
    }
    if(kind==P_UPDATE_BEGIN){
        rx_result r=rx_begin_single(&rx,data,n,recovery_mode==35?restore_version:0);
        if(r==RX_ALREADY){signal(3,0,"Requested version already stored and verified.");active=false;stage=STORED;rx.received=rx.offer.size;message("A newer verified slot is ready. ENTER opens it.");return;}
        if(r!=RX_OK){fail(rx_message(r));return;}
        stage=DOWNLOADING;bar_width=0;message("Receiving calculator program...");signal(0,0,NULL);
    }else if(kind==P_UPDATE_DATA){
        rx_result r=rx_chunk(&rx,data,n);if(r!=RX_OK){fail(rx_message(r));return;}signal(1,rx.received,NULL);
    }else if(kind==P_UPDATE_END){
        if(n){fail("Unexpected verification payload.");return;}
        stage=VERIFYING;message("Checking complete program checksum...");draw();
        rx_result r=rx_verify(&rx);if(r!=RX_OK){fail(rx_message(r));return;}
        last_progress=clock();message("Checksum valid. Waiting for commit...");signal(2,rx.received,NULL);
    }else if(kind==P_UPDATE_READY){
        if(n||!rx.verified){fail("Unexpected commit authorization.");return;}
        stage=INSTALLING;message("Archiving verified program...");draw();active=false;install=true;exiting=true;
    }
}
static void disconnected(void){
    if(usb_open){usb_open=false;srl_Close(&serial);}
    if(pending){usb_UnrefDevice(pending);pending=NULL;}
    parser.used=tx_len=tx_pos=0;seen=capability=ack_pending=false;
    if(exiting)return;
    if(rx.created){active=false;rx_abort(&rx);stage=FAILED;message("USB interrupted. ALPHA to recover from Pi.");}
    else if(stage!=FAILED&&stage!=RESULT&&stage!=STORED&&stage!=HISTORY&&stage!=CONFIRM){active=false;if(stage!=RESTARTING){stage=CONNECTING;wait_since=clock();message("Waiting for USB connection...");}}
}
static usb_error_t event(usb_event_t e,void *data,usb_callback_data_t *cb){
    usb_error_t error=srl_UsbEventCallback(e,data,cb);if(error!=USB_SUCCESS)return error;
    if(e==USB_HOST_CONFIGURE_EVENT&&(usb_GetRole()&USB_ROLE_DEVICE)){
        usb_device_t dev=usb_FindDevice(NULL,NULL,USB_SKIP_HUBS);if(dev&&!usb_open&&!pending)pending=usb_RefDevice(dev);
    }
    if(e==USB_DEVICE_DISCONNECTED_EVENT&&((usb_open&&data==serial.dev)||data==pending))disconnected();
    return USB_SUCCESS;
}
static void start_check(void){
    uint8_t b[10]={source,(uint8_t)source_version,(uint8_t)(source_version>>8),(uint8_t)(source_version>>16),(uint8_t)(source_version>>24),recovery_mode?recovery_mode:manual?19:17,
        (uint8_t)restore_version,(uint8_t)(restore_version>>8),(uint8_t)(restore_version>>16),(uint8_t)(restore_version>>24)};
    rx_init(&rx,2,source_version);
    if(++request_id==0)++request_id;
    if(!send(P_UPDATE_CHECK,request_id,b,recovery_mode==35?10:6))return;
    active=true;last_progress=last_try=clock();
    if(stage!=RESTARTING){stage=CHECKING;message("Checking Pi and signed GitHub release...");}
}
static void service(void){
    usb_HandleEvents();
    if(pending&&!usb_open){usb_device_t d=pending;pending=NULL;
        srl_error_t e=srl_Open(&serial,d,serial_buffer,sizeof serial_buffer,SRL_INTERFACE_ANY,115200);usb_UnrefDevice(d);
        if(e==SRL_SUCCESS){usb_open=true;last_hello=clock()-3*CLOCKS_PER_SEC;}
    }
    if(usb_open){
        if(tx_pos==tx_len&&ack_pending&&send(P_UPDATE_ACK,ack_id,ack,ack_size))ack_pending=false;
        if(tx_pos<tx_len){int n=srl_Write(&serial,tx+tx_pos,tx_len-tx_pos);if(n<0){disconnected();return;}tx_pos+=(uint16_t)n;}
        for(uint8_t i=0;i<8;i++){int n=srl_Read(&serial,in,sizeof in);if(n<0){disconnected();return;}if(!n)break;parser_feed(&parser,in,(size_t)n,packet);if(exiting)return;}
        if(ack_pending)return;
        if(!active&&seen&&capability&&(stage==CONNECTING||stage==RESTARTING)&&elapsed(last_try,4000)&&tx_pos==tx_len)start_check();
        if(elapsed(last_hello,2000)&&send(P_HELLO,0,"PI84/1",6))last_hello=clock();
    }
    if(active&&elapsed(last_progress,150000))fail("Update request timed out.");
    else if(!active&&(stage==CONNECTING||stage==RESTARTING)&&elapsed(wait_since,150000))fail("Pi connection or restart timed out.");
}
static bool identify(uint8_t s,slot_record *r){
    if(slot_read(s,r)&&slot_check(s,r))return true;
    *r=current_slots[s];if(slot_check(s,r))return true;
    for(unsigned i=0;i<sizeof legacy_slots/sizeof legacy_slots[0];i++){
        if(legacy_slots[i].slot!=s)continue;
        *r=legacy_slots[i].record;if(slot_check(s,r))return true;
    }
    return false;
}
static void wait_key(void){while(kb_AnyKey())kb_Scan();do{kb_Scan();}while(!kb_AnyKey());do{kb_Scan();}while(kb_AnyKey());}
static const char *commit_error(uint8_t r){
    switch(r){case UP_ARCHIVE_FAIL:return "Archive write failed.";case UP_META_FAIL:return "Slot marker write failed.";case UP_META_VERIFY_FAIL:return "Slot marker check failed.";default:return "Program readback failed.";}
}
int main(void){
    if(!updater_take(&source,&source_version,&manual)){
        slot_record a,b;bool va=identify(0,&a),vb=identify(1,&b);
        kb_Scan();
        if(!va&&!vb){source=0;source_version=0;}
        else{source=vb&&(!va||b.version>a.version)?1:0;source_version=source?b.version:a.version;}
        manual=true;
    }
    target=0;rx_init(&rx,2,source_version);
    kb_Scan();if(!source_version||kb_IsDown(kb_KeyAlpha))recovery_mode=33;
    void *free_ptr=NULL;free_ram=os_MemChk(&free_ptr);
    graphics();last_try=clock()-5*CLOCKS_PER_SEC;wait_since=clock();draw();
    usb_error_t err=usb_Init(event,NULL,srl_GetCDCStandardDescriptors(),USB_DEFAULT_INIT_FLAGS);
    if(err!=USB_SUCCESS){stage=FAILED;message("USB initialization failed.");}
    bool pressed=true;
    while(!exiting){
        if(err==USB_SUCCESS)service();if(exiting)break;
        kb_Scan();bool key=kb_IsDown(kb_KeyEnter)||kb_IsDown(kb_KeyClear)||kb_IsDown(kb_KeyAlpha)||kb_IsDown(kb_KeyUp)||kb_IsDown(kb_KeyDown);
        if(key&&!pressed){
            if(stage==HISTORY){
                if(kb_IsDown(kb_KeyUp)&&history_index)history_index--;
                else if(kb_IsDown(kb_KeyDown)&&history_index+1<history_count)history_index++;
                else if(kb_IsDown(kb_KeyEnter)){restore_version=history[history_index];stage=CONFIRM;}
                else if(kb_IsDown(kb_KeyClear)){stage=RESULT;message("Recovery cancelled.");}
            }else if(stage==CONFIRM){
                if(kb_IsDown(kb_KeyClear))stage=HISTORY;
                else if(kb_IsDown(kb_KeyEnter)){recovery_mode=35;stage=CONNECTING;wait_since=clock();last_try=clock()-5*CLOCKS_PER_SEC;}
            }else if(stage==FAILED||stage==RESULT||stage==STORED){
                if(kb_IsDown(kb_KeyAlpha)){recovery_mode=33;stage=CONNECTING;last_try=clock()-5*CLOCKS_PER_SEC;wait_since=clock();}
                else if(kb_IsDown(kb_KeyEnter)){open_old=true;exiting=true;}
                else if(kb_IsDown(kb_KeyClear))exiting=true;
            }else if(kb_IsDown(kb_KeyAlpha)&&!active&&!rx.created&&stage==CONNECTING){recovery_mode=33;}
            else if(kb_IsDown(kb_KeyClear)){fail("Cancelled. ALPHA for recovery.");}
        }
        pressed=key;
        if(elapsed(last_draw,40))draw();
    }
    if(err==USB_SUCCESS){disconnected();usb_Cleanup();}
    gfx_End();kb_Reset();
    if(install){
        os_ClrHome();printf("Installing Pi84 update...\nDO NOT POWER OFF.\nPower loss may corrupt\nthe Raspberry Pi SD card.\n");
        uint8_t result=rx_commit(&rx);
        if(result==UP_COMMITTED){
            os_ClrHome();printf("Update installed!\nOpening Pi84...\n");
            int code=os_RunPrgm(slot_program(target),NULL,0,NULL);
            slot_receipt_write(UP_LAUNCH_FAIL,target,rx.offer.version);
            printf("Launch error: %d\nRecover via P84UPD.\nPress any key.\n",code);wait_key();open_old=false;
        }else{printf("%s\nRecover via P84UPD.\nPress any key.\n",commit_error(result));wait_key();open_old=false;}
    }
    if(open_stored){int code=os_RunPrgm(slot_program(target),NULL,0,NULL);printf("Launch error: %d\nPress any key.\n",code);wait_key();open_old=false;}
    if(open_old){updater_set_skip();int code=os_RunPrgm("PI84",NULL,0,NULL);printf("Launch error: %d\nOpen PI84 manually.\nPress any key.\n",code);wait_key();}
    rx_abort(&rx);return 0;
}
