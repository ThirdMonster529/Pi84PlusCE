#include "guide.h"
#include <string.h>

typedef struct {const char *title,*body;} topic_t;
static const topic_t topics[]={
    {"Home and connection","Power Pi; connect TI-84 via OTG data USB. Open PI84 in Cesium/CEAshell. Arrows select an app, ENTER opens, MODE opens Settings, CLEAR exits Home. READY means AI online; LINK/OFFLINE check connection."},
    {"Wi-Fi and API setup","MODE > Start Wi-Fi / API setup; confirm. Join setup Wi-Fi shown in Connection information. Open http://10.42.0.1 and enter Wi-Fi/API details. Use trusted location; default setup password is shared."},
    {"Chat navigation","Home > AI Chat. LEFT/RIGHT selects camera or message field; ENTER opens. UP/DOWN scrolls pages. CLEAR cancels active response or returns Home. MODE opens Settings."},
    {"Typing and editing","Green letters: ALPHA cycles abc/ABC/123; 2nd cycles symbols. LEFT/RIGHT moves cursor; UP/DOWN start/end; DEL erases; ENTER submits; CLEAR cancels. MODE preserves normal draft."},
    {"Saved conversations","MODE > Saved conversations. ENTER opens/new; LEFT/RIGHT pages; ALPHA renames. 2nd lifts, UP/DOWN moves, 2nd saves; CLEAR cancels. DEL confirms deletion. History lives on Pi."},
    {"Edit and resend","2nd selects messages; UP/DOWN picks prompt; ENTER edits/resends into new branch. RIGHT views saved photo; CLEAR exits selection."},
    {"Camera","Home > Camera works without vision model. LEFT/RIGHT fit/fill; ENTER captures, CLEAR closes. Retake, Cancel or Accept. Accept requires vision model and opens draft. Only submit sends photo to AI."},
    {"Themes","MODE > Themes. LEFT/RIGHT preview; ENTER saves. 2nd edit/copy; UP/DOWN color; 2nd R/G/B; LEFT/RIGHT adjusts. ALPHA names; DEL twice deletes. + twice exports, - twice imports/replaces."},
    {"Display settings","MODE > Display settings. UP/DOWN row; LEFT/RIGHT preview; ENTER save; 2nd defaults; CLEAR cancel. Font, spacing, shape, layout, scrollbar, animation."},
    {"Pi system information","Home > System refreshes every 3 sec; ENTER refreshes. Wi-Fi IPv4, CPU, RAM, root disk, temperature, signal, uptime and versions. N/A means unavailable."},
    {"Pi power menu","Home > Power: restart or shut down, then confirm. Cancel is default. Wait for Linux halt and SD activity to stop before disconnecting. USB loss alone is not proof. Never cut power during boot/update."},
    {"Models and effort","MODE > AI settings. UP/DOWN row, LEFT/RIGHT changes. GPT-OSS text; Qwen vision. More effort may increase token usage; ENTER save; 2nd reset."},
    {"Response length and tokens","AI settings: Concise/Balanced/Detailed; generated token limit 512-4096 (includes reasoning). Default 1024. Input/history/photos count separately."},
    {"Rate limits and usage","MODE > Token / rate usage; ENTER refresh. Not account-wide. Wait cooldown on rate limit or reduce effort/tokens. Provider/account limits vary."},
    {"Software updates","Pi checks GitHub on Wi-Fi and every 15 min; activates only when safe. Update offer: LEFT/RIGHT choose, ENTER confirms, CLEAR dismisses. MODE > Check for update retries. IMPORTANT: DO NOT POWER OFF or unplug USB during update. SD card may corrupt."},
    {"Wi-Fi manager","MODE > Wi-Fi manager. ALPHA saved networks; ENTER select/confirm; 2nd scans. New password: Start Wi-Fi / API setup."},
    {"Search and favorites","MODE > Search conversations or Favorite prompts. ENTER opens; 2nd adds favorite, DEL confirms deletion. In editor MODE saves draft as favorite."},
    {"Providers and context","MODE > AI providers selects configured profile. Dashboard configures endpoint/key/model. Custom instructions apply to future prompts. Smart context uses local excerpts."},
    {"Dashboard and gallery","MODE > Local dashboard: expiring HTTPS address/PIN. Same Wi-Fi; verify certificate fingerprint. 2nd closes. MODE > Image gallery views saved photos."},
    {"Rollback","MODE > Rollback update confirms retained Pi runtime (requires hardened bootstrap). After restart hold 2nd launching PI84 to choose older verified slot. New signed update can follow."},
    {"Recovery and privacy","Keep old slot on failure; hold 2nd launching PI84. Chats/photos live on Pi; submitted content sent to chosen provider. Official OTA needs your trusted signing key."},
    {"Interactive graph","Home > Graph. ALPHA edit: x^2;sin(x) (two curves), radians. Arrows pan, +/- zoom, ENTER reset, 2nd trace first curve. CLEAR returns. Samples approximate; no AI."},
    {"SSH terminal","Owner enables local Linux account on Pi. ENTER edits/submits line, MODE masks/unmasks, 2nd interrupts, CLEAR closes. Login required; no remote hosts. Full guide on website."},
    {"Internet search","Owner configures Brave API token on Pi. Type search, ENTER, select result. ENTER on details opens draft; send only if wanted. Unverified snippets; URLs not loaded."},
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
