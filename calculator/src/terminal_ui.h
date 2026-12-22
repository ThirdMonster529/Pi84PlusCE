#ifndef PI84_TERMINAL_UI_H
#define PI84_TERMINAL_UI_H
#include <stdbool.h>
#include <stdint.h>
enum { TERM_START, TERM_SEND, TERM_POLL, TERM_CLOSE, TERM_INTERRUPT, TERM_IDLE=255 };
enum { TERM_READY=1, TERM_SECRET=2, TERM_AUTH=4 };
typedef struct {
    bool alive, ready, secret, authenticated, editing, mask, follow;
    uint8_t pending, inflight;
} term_ui_t;
void term_reset(term_ui_t *s);
// Returns true if a draft must be wiped on a changed/expired prompt.
bool term_status(term_ui_t *s, bool alive, uint8_t flags);
bool term_enter(term_ui_t *s);
void term_cancel(term_ui_t *s);
void term_sent(term_ui_t *s, uint8_t action);
#endif
