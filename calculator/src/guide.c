#include "guide.h"
#include <string.h>

typedef struct {const char *title,*body;} topic_t;
static const topic_t topics[]={
    {"Getting connected",
     "Power the Pi and connect the TI-84 to its USB data port using the OTG host adapter. Open PI84 through Cesium or CEAshell. READY means the Pi has a working AI connection. LINK or OFFLINE means you may need to wait or check setup. The calculator has no direct Internet connection."},
    {"Wi-Fi and API setup",
     "MODE > Start Wi-Fi / API setup. Confirm Start setup; Cancel is selected by default. Join the setup Wi-Fi on a phone or PC. Connection information shows the network name, password and portal URL. If no popup opens, visit http://10.42.0.1. Enter a valid Groq key and Wi-Fi details, then wait for READY. Use a trusted location; the default setup password is shared."},
    {"Chat navigation",
     "LEFT / RIGHT highlight the camera or message field. ENTER opens the selected control. UP / DOWN scroll messages; the right scrollbar shows the current page. Arrows show older/newer pages. MODE opens the scrollable Settings menu. While receiving an answer, CLEAR cancels the request. Start a new conversation to change topics."},
    {"Typing and editing",
     "Use the green letters printed on the calculator. ALPHA cycles abc, ABC and 123. 2nd toggles the symbols layer. LEFT / RIGHT move the cursor, UP / DOWN go to the start or end, and DEL erases left of the cursor. ENTER sends. CLEAR cancels. MODE opens settings without losing a normal draft."},
    {"Saved conversations",
     "MODE > Saved conversations. UP / DOWN select a conversation or + New conversation; ENTER opens it. LEFT / RIGHT change list pages. ALPHA opens the selected chat name editor. 2nd lifts the selected chat; UP / DOWN moves it across pages. Press 2nd again to save the order, or CLEAR to cancel. DEL asks before deleting. Chats and their order are stored on the Pi."},
    {"Edit and resend",
     "In a saved chat, press 2nd to select messages. UP / DOWN choose one of your saved prompts. ENTER opens its editor. Resend creates a new conversation branch, leaving the original unchanged. RIGHT on a selected photo message opens a local photo preview. CLEAR exits selection."},
    {"Camera",
     "Choose a vision-capable model in AI settings or AI providers. Highlight the camera and press ENTER to open its live preview. LEFT / RIGHT switch view size. ENTER takes a photo at the configured still resolution (12 MP by default). Focus runs just before capture. The preview is low resolution; the full prepared JPEG is sent to the selected provider. In the still preview, select Retake, Accept, or Cancel. Accept opens the prompt editor; send with ENTER. CLEAR closes the camera. GPT-OSS is text only."},
    {"Themes",
     "MODE > Themes. LEFT/RIGHT previews 12 presets and saved customs; ENTER saves. 2nd edits or copies into one of four custom slots. UP/DOWN chooses a color, 2nd chooses R/G/B, LEFT/RIGHT changes it. ENTER saves; CLEAR cancels. ALPHA renames; DEL twice removes a custom. Press + twice to send saved appearance to Pi; - twice loads Pi appearance, replacing local themes. Export before editing dashboard."},
    {"Display settings",
     "MODE > Display settings. UP/DOWN selects font, spacing, bubble shape, layout, scrollbar or waiting animation. LEFT/RIGHT changes the option and previews it. ENTER saves; 2nd previews defaults; CLEAR cancels. Menus and editor keep normal text. Hiding the scrollbar does not disable scrolling."},
    {"Pi system information",
     "MODE > Pi system information reports the Pi version and calculator version, CPU temperature, CPU usage, RAM used and uptime. Values update about every three seconds when connected. ENTER refreshes; CLEAR returns to Settings. N/A means that metric is unavailable."},
    {"Pi power menu",
     "MODE > Pi power menu offers Restart and Shut down. Select an action, then confirm explicitly; Cancel is the default. Never disconnect the Pi while it is shutting down. Wait for SD card activity to stop. Restart will temporarily disconnect Wi-Fi and USB. Power requests are refused during update staging and probation. Do not cut power while Linux is booting or updating; the SD card may corrupt."},
    {"Models and effort",
     "MODE > AI settings. UP / DOWN select a row; LEFT / RIGHT change it. GPT-OSS 120B is text only; Qwen supports images. Low effort is fast and saves tokens. Higher effort may give more thorough answers but uses quota faster. Qwen also offers no reasoning. ENTER saves; 2nd resets preferences."},
    {"Response length and tokens",
     "Choose Concise, Balanced or Detailed for answer style. Token limit is separate: 512 to 4096 generated tokens, default 1024. One token is roughly four English characters. Reasoning shares the generated-token cap; input, history and photos count separately. High limits may consume the free quota quickly."},
    {"Rate limits and usage",
     "MODE > Token / rate usage shows recent requests and tokens for the selected model. ENTER refreshes it. Estimates are not an account-wide usage meter. If the API says rate limited, wait for the cooldown, lower effort or the token cap, and try again. Actual limits depend on the provider and account."},
    {"Software updates",
     "The Pi checks GitHub after Wi-Fi connects and every 15 minutes. It waits for idle before restarting; old slots must disconnect first. A centered dialog offers calculator updates. LEFT/RIGHT chooses Dismiss or Update; ENTER confirms, CLEAR dismisses. Dismissed or attempted versions are remembered. MODE > Check for update retries manually. P84UPD exits chat before downloading. IMPORTANT: DO NOT POWER OFF or unplug USB during any update, including Pi restarts. An interrupted write may corrupt the SD card. Wait until the update finishes."},
    {"Wi-Fi manager","MODE > Wi-Fi manager scans nearby networks with signal strength. ALPHA switches to saved networks; ENTER selects a saved profile, then confirm. 2nd rescans nearby Wi-Fi. For a new password, use Start Wi-Fi / API setup."},
    {"Search and favorites","MODE > Search conversations. Type words from a title or message; ENTER opens matches. MODE > Favorite prompts. ENTER loads a favorite into the message editor; 2nd adds a prompt. DEL requires confirmation to delete. During message editing, MODE > Save draft as favorite saves the current text without sending."},
    {"Providers and context","MODE > AI providers switches between configured profiles. Configure API endpoints, keys and model IDs on the dashboard. Custom instructions apply to future messages. Smart context uses local excerpts of earlier messages, saving tokens without extra AI calls. The complete conversation stays saved."},
    {"Dashboard and gallery","MODE > Local dashboard shows an expiring HTTPS address and six-digit PIN. Open it on a device on the same Wi-Fi; verify the self-signed certificate fingerprint. Manage profiles, chats and settings. 2nd closes the dashboard. MODE > Image gallery opens saved photos across conversations."},
    {"Rollback","MODE > Rollback update restores the retained previous Pi runtime only with the updated v0.4.0 stable bootstrap installed via SSH. Confirm the action. After restart, exit and hold 2nd while launching PI84 to select the older valid calculator slot. A newer signed release can update again."},
    {"Recovery and privacy",
     "If an update fails, do not erase the old slot. Reopen PI84 or the previous known-good P84A/P84B in Cesium. Hold 2nd while launching PI84 to choose the other verified slot. Connection information helps diagnose USB or Wi-Fi issues. Chats and photos live on the Pi; submitted content is sent to the selected provider."}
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
