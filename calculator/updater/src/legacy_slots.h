/* Exact known legacy release payloads, never a version guess on name alone. */
static const struct {uint8_t slot;slot_record record;} legacy_slots[]={
    {0,{0x000301UL,30425,0x29f86825UL}}, /* 0.3.1 P84A */
    {1,{0x000301UL,30408,0x263172acUL}}, /* 0.3.1 P84B */
    {0,{0x000302UL,34000,0x7b56da50UL}}, /* 0.3.2 P84A */
    {1,{0x000302UL,33970,0x244274e4UL}}, /* 0.3.2 P84B */
    {0,{0x000303UL,37724,0x6868cd90UL}}, /* 0.3.3 P84A */
    {1,{0x000303UL,37759,0xfb1c3fecUL}}, /* 0.3.3 P84B */
    {0,{0x000304UL,41944,0xa8614c42UL}}, /* 0.3.4 P84A */
    {1,{0x000304UL,41923,0xea82662bUL}}, /* 0.3.4 P84B */
    {0,{0x000400UL,46407,0x5e8489ffUL}}, /* 0.4.0 P84A */
    {1,{0x000400UL,46421,0xef9bc02cUL}}, /* 0.4.0 P84B */
    {0,{0x000401UL,46414,0x50b452d0UL}}, /* 0.4.1 P84A */
    {1,{0x000401UL,46442,0x25e4ef21UL}}, /* 0.4.1 P84B */
};
