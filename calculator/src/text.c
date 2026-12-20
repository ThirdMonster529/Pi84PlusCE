#include "text.h"
line_t text_line(const char *s, uint16_t len, uint16_t start, uint16_t max_width, width_fn width) {
    line_t line={start,start,start,0};
    uint16_t pos=start, w=0, last_space=start, space_w=0;
    while(pos<len && s[pos]!='\n') {
        uint16_t cw=width(s[pos]);
        if(w+cw>max_width && pos>start) {
            if(s[pos]==' ') {
                line.end=pos; line.width=w;
                while(line.end>start && s[line.end-1]==' ') { --line.end; line.width-=width(' '); }
                while(pos<len && s[pos]==' ') pos++;
                line.next=pos;
            } else if(last_space>start) {
                line.end=last_space; line.width=space_w; pos=last_space;
                while(pos<len && s[pos]==' ') pos++;
                line.next=pos;
            } else {
                line.end=pos; line.next=pos; line.width=w;
            }
            return line;
        }
        if(s[pos]==' ' && pos>start && s[pos-1]!=' ') { last_space=pos; space_w=w; }
        w+=cw; pos++;
    }
    line.end=pos; line.width=w;
    line.next=pos+(pos<len && s[pos]=='\n');
    return line;
}
