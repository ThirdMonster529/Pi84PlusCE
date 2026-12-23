#include "guide.h"
#include <string.h>

typedef struct {const char *title,*body;} topic_t;
static const topic_t topics[]={
    {"Home and connection","Power Pi; connect TI-84 via OTG data USB. Open PI84 in Cesium/CEAshell. Arrows select an app, ENTER opens, MODE opens Settings, CLEAR exits Home. READY means AI online; LINK/OFFLINE check connection."},
    {"Wi-Fi and API setup","Settings > Wi-Fi & Internet > Start Wi-Fi / API setup; confirm. Join setup Wi-Fi shown in Connection information. Open http://10.42.0.1 and enter Wi-Fi/API details. Use trusted location; default setup password is shared."},
    {"Chat navigation","Home > AI Assistant > Continue chat. LEFT/RIGHT selects camera or message field; ENTER opens. UP/DOWN scrolls pages. CLEAR cancels active response or returns AI Assistant. MODE opens chat options."},
    {"Typing and editing","Green letters: ALPHA cycles abc/ABC/123; 2nd cycles symbols. LEFT/RIGHT moves cursor; UP/DOWN start/end; DEL erases; ENTER submits; CLEAR cancels. MODE preserves normal draft."},
    {"Saved conversations","AI Assistant > Saved chats. ENTER opens/new; LEFT/RIGHT pages; ALPHA renames. 2nd lifts, UP/DOWN moves, 2nd saves; CLEAR cancels. DEL confirms deletion. History lives on Pi."},
    {"Edit and resend","2nd selects messages; UP/DOWN picks prompt; ENTER edits/resends into new branch. RIGHT views saved photo; CLEAR exits selection."},
    {"Camera","Home > Camera works without vision model. 2nd Speed/Detail; UP/DOWN zoom; LEFT/RIGHT fit/fill; ENTER captures, CLEAR closes. Retake, Cancel or Accept. Accept requires vision model and opens draft. Only submit sends photo to AI."},
    {"Themes","Settings > Appearance > Themes. LEFT/RIGHT preview; ENTER saves. 2nd edit/copy; UP/DOWN color; 2nd R/G/B; LEFT/RIGHT adjusts. ALPHA names; DEL twice deletes. + twice exports, - twice imports/replaces."},
    {"Display settings","Settings > Appearance > Display settings. UP/DOWN row; LEFT/RIGHT preview; ENTER save; 2nd defaults; CLEAR cancel. Font, spacing, shape, layout, scrollbar, animation."},
    {"Pi system information","Home > Device info refreshes every 3 sec; ENTER refreshes. Wi-Fi IPv4, CPU, RAM, root disk, temperature, signal, uptime and versions. N/A means unavailable."},
    {"Pi power menu","Home > Power: restart or shut down, then confirm. Cancel is default. Wait for Linux halt and SD activity to stop before disconnecting. USB loss alone is not proof. Never cut power during boot/update."},
    {"Models and effort","AI Assistant > AI settings. UP/DOWN row, LEFT/RIGHT changes. GPT-OSS text; Qwen vision. More effort may increase token usage; ENTER save; 2nd reset."},
    {"Response length and tokens","AI settings: Concise/Balanced/Detailed; generated token limit 512-4096 (includes reasoning). Default 1024. Input/history/photos count separately."},
    {"Rate limits and usage","AI Assistant > Usage & limits; ENTER refresh. Not account-wide. Wait cooldown on rate limit or reduce effort/tokens. Provider/account limits vary."},
    {"Software updates","Pi checks GitHub on Wi-Fi and every 15 min; activates only when safe. Update offer: LEFT/RIGHT choose, ENTER confirms, CLEAR dismisses. Settings > Software update > Check for update retries. IMPORTANT: DO NOT POWER OFF or unplug USB during update. SD card may corrupt."},
    {"Wi-Fi manager","Settings > Wi-Fi & Internet > Wi-Fi manager. ALPHA saved networks; ENTER select/confirm; 2nd scans. New password: Start Wi-Fi / API setup."},
    {"Search and favorites","AI Assistant > Chat tools. ENTER opens; 2nd adds favorite, DEL confirms deletion. In editor MODE saves draft as favorite."},
    {"Providers and context","AI Assistant > AI settings > AI providers selects configured profile. Dashboard configures endpoint/key/model. Custom instructions apply to future prompts. Smart context uses local excerpts."},
    {"Dashboard and gallery","Settings > Advanced > Local dashboard: expiring HTTPS address/PIN. Same Wi-Fi; verify certificate fingerprint. 2nd closes. AI Assistant > Chat tools > Image gallery views saved photos."},
    {"Rollback","Settings > Advanced > Rollback update confirms retained Pi runtime (requires hardened bootstrap). After restart hold 2nd launching PI84 to choose older verified slot. New signed update can follow."},
    {"Recovery and privacy","Keep old slot on failure; hold 2nd launching PI84. Chats/photos live on Pi; submitted content sent to chosen provider. Official OTA needs your trusted signing key."},
    {"SSH terminal","Settings > Advanced > SSH terminal. Owner enables local Linux account. ENTER edits/submits; commands visible, login and common password prompts masked. MODE masks other prompts. UP/DOWN scroll, 2nd interrupts, CLEAR cancels/closes. Login required."},
};
uint8_t guide_count(void){return (uint8_t)(sizeof topics/sizeof topics[0]);}
const char *guide_title(uint8_t i){return topics[i<guide_count()?i:0].title;}
const char *guide_body(uint8_t i){return topics[i<guide_count()?i:0].body;}
uint16_t document_lines(const char *body,width_fn width){
    uint16_t count=0,pos=0,len=(uint16_t)strlen(body);
    while(pos<len){
        line_t l=text_line(body,len,pos,DOCUMENT_WIDTH,width);
        if(l.next<=pos)break;
        count++;pos=l.next;
    }
    return count;
}
uint16_t document_max_scroll(const char *body,width_fn width){
    uint16_t n=document_lines(body,width);
    return n>DOCUMENT_LINES?n-DOCUMENT_LINES:0;
}
uint16_t document_move(uint16_t scroll,int direction,uint16_t max){
    if(scroll>max)scroll=max;
    if(direction<0&&scroll)scroll--;
    else if(direction>0&&scroll<max)scroll++;
    return scroll;
}
