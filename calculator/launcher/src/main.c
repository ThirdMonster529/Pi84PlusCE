#include <tice.h>
#include <keypadc.h>
#include <stdio.h>
#include "../../src/slots.h"
#include "initial.h"
int main(void){
    slot_record a,b;
    bool va=slot_read(0,&a)&&slot_check(0,&a);
    bool vb=slot_read(1,&b)&&slot_check(1,&b);
    if(!va){a=(slot_record){INITIAL_VERSION,INITIAL_SIZE,INITIAL_CRC};va=slot_check(0,&a);}
    if(!va&&!vb){
        os_ClrHome();printf("No valid Pi84 slot.\nTransfer P84A.8xp\nfrom initial package.\n");
        return 1;
    }
    // Newest valid slot by default. Hold 2nd as the launcher opens for recovery.
    kb_Scan();
    bool recovery=kb_IsDown(kb_Key2nd);
    uint8_t chosen=vb&&(!va||b.version>a.version)?1:0;
    if(recovery&&va&&vb)chosen=1-chosen;
    // os_RunPrgm replaces this program context, as documented by CEdev.
    int result=os_RunPrgm(slot_program(chosen),NULL,0,NULL);
    if(va&&vb) result=os_RunPrgm(slot_program(1-chosen),NULL,0,NULL);
    os_ClrHome();printf("Pi84 launch failed: %d\n",result);
    return 1;
}
