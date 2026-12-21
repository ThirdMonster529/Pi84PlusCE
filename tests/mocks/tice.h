#ifndef MOCK_TICE
#define MOCK_TICE
#include <stddef.h>
size_t os_MemChk(void **free);
#define OS_TYPE_PROT_PRGM 6
#define OS_TYPE_APPVAR 21
#endif
