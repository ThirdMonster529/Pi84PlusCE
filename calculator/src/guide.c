#include "guide.h"
#include <string.h>

typedef struct {const char *title,*body;} topic_t;
static const topic_t topics[]={
    {"Home and connection","Power Pi; connect TI-84 via OTG data USB. Open PI84 in Cesium/CEAshell. Arrows select an app, ENTER opens, MODE opens Settings, CLEAR exits Home. READY means AI online; LINK/OFFLINE check connection."},
    {"Wi-Fi and API setup","Settings > Wi-Fi & Internet > Start Wi-Fi / API setup; confirm. Join setup Wi-Fi shown in Wi-Fi & Internet > Connection information. Open http://10.42.0.1 and enter Wi-Fi/API details. Use trusted location; default setup password is shared."},
    {"Chat navigation","Home > AI Assistant > Continue chat. LEFT/RIGHT selects camera or message field; ENTER opens. UP/DOWN scrolls pages. CLEAR cancels active response or returns AI Assistant. MODE opens chat options."},
    {"Typing and editing","Green letters: ALPHA cycles abc/ABC/123; 2nd cycles symbols. LEFT/RIGHT moves cursor; UP/DOWN start/end; DEL erases; ENTER submits; CLEAR cancels. MODE preserves normal draft."},
    {"Saved conversations","AI Assistant > Saved chats. ENTER opens/new; LEFT/RIGHT pages; ALPHA renames. 2nd lifts, UP/DOWN moves, 2nd saves; CLEAR cancels. DEL confirms deletion. History lives on Pi."},
    {"Edit and resend","2nd selects messages; UP/DOWN picks prompt; ENTER edits/resends into new branch. RIGHT views saved photo; CLEAR exits selection."},
    {"Camera","Home > Camera works without vision model. 2nd Speed/Detail; UP/DOWN zoom; LEFT/RIGHT fit/fill; ENTER captures, CLEAR closes. Retake, Cancel or Accept. Accept requires vision model and opens draft. Only submit sends photo to AI."},
    {"Themes","Settings > Appearance > Themes. LEFT/RIGHT preview; ENTER saves. 2nd edit/copy; UP/DOWN color; 2nd R/G/B; LEFT/RIGHT adjusts. ALPHA names; DEL twice deletes. + twice exports, - twice imports/replaces."},
    {"Display settings","Settings > Appearance > Display settings. UP/DOWN row; LEFT/RIGHT preview; ENTER save; 2nd defaults; CLEAR cancel. Font, spacing, shape, layout, scrollbar, animation."},
    {"Pi system information","Settings > Device info refreshes every 3 sec; ENTER refreshes. Wi-Fi IPv4, CPU, RAM, root disk, temperature, signal, uptime and versions. N/A means unavailable."},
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
    {"Installed apps","Home > Apps lists local installations without connecting to the online store. ENTER opens installed version directly. ALPHA shows app details and uninstall. Use LEFT/RIGHT for pages. 2nd switches to App Store. Native apps use signed firmware handlers; third-party apps use restricted SDK."},
    {"App Store","Home > App Store fetches the online catalog. ENTER opens detail and confirms installation or update. ALPHA cycles downloads, ratings, newest, verified and updates. 2nd opens installed apps; in Updates it updates only apps with unchanged permissions. Verified apps ship in the official firmware."},
    {"Storage","Settings > Storage shows Linux/other, installed packages, saved app data and available space. ENTER manages apps by size. DEL in app details removes an app; DEL again changes whether data is removed. ENTER confirms. Pi84 keeps 500 MB free. Updates preserve saved data."},
    {"Developer apps","Use the App Store website Developer Studio to make SDK 2 packages. Create a local developer key, sign a test package, follow the SCP and sudo install command. Test only on your own Pi. Keep the private key private. Developer packages cannot sign official OTA or publish to other devices."},
    {"Messages","Pair an iPhone with the Pi (bluetoothctl over SSH if not yet paired). Settings > Wi-Fi & Internet > Bluetooth > Paired phones: select phone. In iPhone Bluetooth settings enable Show Notifications and in Messages enable Retry as SMS Text Message. Recent inbox selects a message; New message enters number and text, then Confirm. Reply works for phone numbers only. Submitted is not Delivered. Check phone before retrying unknown result. RCS untested."},
    {"Contacts","Pair and select phone in Bluetooth. Enable Sync Contacts for Pi in iPhone Bluetooth settings. Contacts > Phone contacts: enter page (1 first), then select a name to view numbers. Text this contact opens a compose flow. No contact data goes to AI or App Store."},
    {"Email","Settings > Advanced > Local dashboard: join same Wi-Fi, open HTTPS address, check fingerprint and enter PIN. Official apps > Email: choose iCloud, Gmail, Yahoo or Other; enter email and provider app password, Save. Gmail app passwords may not be available. Outlook OAuth unsupported. Inbox lists recent messages; select one to read or Reply. Compose enters recipient, subject and message. Confirm sends once; check mail if result unknown."},
    {"Weather","Select Search city and type a specific city name. Internet required. Forecast uses Open-Meteo; displays temperature, wind, humidity and seven-day highs/lows. CLEAR returns to app. Not a severe-weather alert service."},
    {"Online Chess","Create a personal access token at lichess.org/account/oauth/token; choose board:play. Save it in Local dashboard > Official apps > Online Chess. Start a compatible game on Lichess. Ongoing games shows game ID and position; Play a move enters ID and UCI move (e.g. e2e4), then confirm. No engine assistance."},
    {"Smart Home","Create a Home Assistant long-lived access token. Open Local dashboard > Official apps > Smart Home; enter HTTPS origin, token and up to 20 light/switch entity IDs. Refresh devices; choose on/off and type allowed entity. Confirm before sending. Credentials stay on Pi."},
    {"Bluetooth setup","Pair on phone using bluetoothctl over SSH. Settings > Wi-Fi & Internet > Bluetooth > Paired phones, select a name. Enable Show Notifications and Sync Contacts on iPhone. If Bluetooth dependencies are missing, follow the website setup guide. Phone calls, keyboards, photos and Android testing are not yet supported."},
    {"App troubleshooting","Check Pi is connected and both versions match. Apps opens locally; App Store and network apps need Internet. For phone errors confirm paired phone and permissions, then retry only reads. Never retry an uncertain send before checking your phone. For mail use dashboard to update setup. Keep app data during reinstall unless intentionally deleting."},
    {"Music Remote","Select your paired phone in Bluetooth settings and play music on it. Apps > Music Remote: Play/Pause, Previous, Next and Refresh. 2nd refreshes. Connect media attempts AVRCP control only; phone support varies. Get cover art optionally looks up album and artist online after approval. No Spotify credentials or Premium needed by Pi84."},

};
uint8_t guide_count(void){return (uint8_t)(sizeof topics/sizeof topics[0]);}
const char *guide_title(uint8_t i){return topics[i<guide_count()?i:0].title;}
const char *guide_body(uint8_t i){return topics[i<guide_count()?i:0].body;}
static const char *const categories[]={"Getting started","AI Assistant","Official apps","Connections","App Store","System & storage","Developer mode","Troubleshooting"};
static const uint8_t category_topics[][9]={
    {0,1,3,6,255},
    {2,4,5,11,12,13,16,17,255},
    {26,27,28,29,30,31,34,255},
    {1,15,32,255},
    {22,23,24,255},
    {7,8,9,10,14,18,19,24,255},
    {25,21,255},
    {20,33,255}
};
uint8_t guide_category_count(void){return sizeof categories/sizeof categories[0];}
const char *guide_category_title(uint8_t c){return categories[c<guide_category_count()?c:0];}
uint8_t guide_category_size(uint8_t c){
    if(c>=guide_category_count())return 0;
    uint8_t n=0;while(n<9&&category_topics[c][n]!=255)n++;return n;
}
uint8_t guide_category_topic(uint8_t c,uint8_t i){return i<guide_category_size(c)?category_topics[c][i]:0;}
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
