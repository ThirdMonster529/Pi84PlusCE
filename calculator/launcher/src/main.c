#include <tice.h>
#include <keypadc.h>
#include <stdio.h>
#include "../../src/slots.h"
#include "initial.h"
int main(void){
    slot_record a;
    bool valid=slot_read(0,&a)&&slot_check(0,&a);
    if(!valid){a=(slot_record){INITIAL_VERSION,INITIAL_SIZE,INITIAL_CRC};valid=slot_check(0,&a);}
    kb_Scan();
    if(valid&&!kb_IsDown(kb_Key2nd)&&!kb_IsDown(kb_KeyAlpha))
        os_RunPrgm(slot_program(0),NULL,0,NULL);
    os_RunPrgm("P84UPD",NULL,0,NULL);
    os_ClrHome();printf("Pi84 recovery unavailable.\nInstall P84UPD.8xp.\n");
    return 1;
}
