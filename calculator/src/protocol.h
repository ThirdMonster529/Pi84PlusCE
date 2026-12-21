#ifndef PI84_PROTOCOL_H
#define PI84_PROTOCOL_H
#include <stdint.h>
#include <stddef.h>
#include <stdbool.h>

#define P_MAX 1024
#define P_OVERHEAD 11
#define P_FRAME (P_MAX + P_OVERHEAD)
enum {
    P_HELLO=1, P_CHAT, P_CAPTURE, P_IMAGE_CHAT, P_NEW_CHAT, P_SETUP,
    P_CANCEL, P_DISCARD, P_UPDATE_CHECK, P_PREF_SET, P_CHAT_LIST, P_CHAT_OPEN, P_CHAT_PAGE,
    P_CHAT_RENAME, P_CHAT_DELETE, P_EDIT_CHAT, P_LIVE_FRAME, P_LIVE_STOP, P_CHAT_CURRENT, P_USAGE_GET, P_SAVED_PHOTO, P_UPDATE_ACK, P_UPDATE_REPORT, P_CHAT_MOVE, P_SYSTEM_GET, P_POWER, P_TOOL_LIST, P_TOOL_ACTION, P_ROLLBACK, P_STATUS=129, P_CHUNK, P_DONE, P_ERROR,
    P_PREVIEW_BEGIN, P_PREVIEW_DATA, P_PREVIEW_END, P_UPDATE_BEGIN, P_UPDATE_DATA, P_UPDATE_END, P_UPDATE_NONE, P_PREF_STATE, P_LIST_BEGIN, P_LIST_ROW, P_PAGE_BEGIN,
    P_MESSAGE_BEGIN, P_MESSAGE_DATA, P_MESSAGE_END, P_USAGE_STATE, P_LIVE_END, P_CHAT_TITLE, P_UPDATE_CAPS, P_UPDATE_READY, P_UPDATE_REPORT_OK, P_UPDATE_PROGRESS, P_FEATURES, P_SYSTEM_STATE, P_TOOL_BEGIN, P_TOOL_ROW, P_TOOL_TEXT, P_PROVIDER_STATE, P_QUOTA_STATE
};
typedef void (*packet_cb)(uint8_t kind, uint16_t id, const uint8_t *data, uint16_t n);
typedef struct { uint8_t buf[P_FRAME]; uint16_t used; } parser_t;
uint16_t packet_encode(uint8_t *out, uint8_t kind, uint16_t id, const void *data, uint16_t n);
void parser_feed(parser_t *p, const uint8_t *bytes, size_t n, packet_cb cb);
#endif
