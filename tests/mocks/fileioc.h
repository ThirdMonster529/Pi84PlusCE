#include <stdint.h>
#include <stddef.h>
uint8_t ti_Open(const char *,const char *);
uint8_t ti_OpenVar(const char *,const char *,uint8_t);
int ti_Close(uint8_t);
size_t ti_Read(void *,size_t,size_t,uint8_t);
size_t ti_Write(const void *,size_t,size_t,uint8_t);
uint16_t ti_GetSize(uint8_t);
int ti_IsArchived(uint8_t);
int ti_SetArchiveStatus(uint8_t,uint8_t);
int ti_Delete(const char *);
int ti_DeleteVar(const char *,uint8_t);

int ti_Resize(size_t,uint8_t);
int ti_Rewind(uint8_t);
