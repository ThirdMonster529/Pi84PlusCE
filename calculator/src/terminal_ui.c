#include "terminal_ui.h"
void term_reset(term_ui_t *s) {
    *s=(term_ui_t){.secret=true,.mask=true,.follow=true,.pending=TERM_IDLE,.inflight=TERM_IDLE};
}
bool term_status(term_ui_t *s,bool alive,uint8_t flags) {
    bool ready=alive&&(flags&TERM_READY), secret=!alive||(flags&TERM_SECRET), auth=alive&&(flags&TERM_AUTH);
    // Never send an already typed password to a shell that appeared later,
    // or a normal command to a newly arrived password prompt.
    bool changed=ready!=s->ready||secret!=s->secret||auth!=s->authenticated;
    bool wipe=(s->editing||s->pending==TERM_SEND)&&(!alive||changed);
    s->alive=alive;s->ready=ready;s->secret=secret;s->authenticated=auth;
    if(wipe){s->editing=false;s->pending=TERM_IDLE;s->mask=true;}
    if(!alive&&s->pending!=TERM_CLOSE)s->pending=TERM_IDLE;
    return wipe;
}
bool term_enter(term_ui_t *s) {
    // Poll state is deliberately irrelevant to local editing.
    if(!s->alive||!s->ready||s->pending!=TERM_IDLE)return false;
    if(s->editing){s->editing=false;s->pending=TERM_SEND;}
    else if(s->inflight!=TERM_SEND&&s->inflight!=TERM_CLOSE){
        s->editing=true;s->mask=s->secret;s->follow=true;
    }else return false;
    return true;
}
void term_cancel(term_ui_t *s) {
    s->editing=false;s->mask=true;s->pending=TERM_IDLE;
}
void term_sent(term_ui_t *s,uint8_t action) {
    if(s->pending==action)s->pending=TERM_IDLE;
    s->inflight=action;
}
