# A11 (G10P) render jobs: geometry (TA) and fragment (3D), offline RE

Phase 2.1, started 2026-12-04. Sources: the G10P firmware (`gfx-t8015.bin`,
disassembled as Thumb, file offset = firmware address) and the AGXG10P kext's
`__TEXT_EXEC` disassembly (`g10p_exec.asm`, linked at 0; its `adrp` target
`-0x1610000` is kext `__TEXT` + 0x5c0). No Apple bytes here: offsets and
meanings only. Tools: `tools/g10p_skuops.py` (ops the kext emits) and
`tools/g10p_regmap.py` (RGX writes of a firmware handler, symbolic).

## SKU (microsequence) dispatcher

Firmware `0xda4e`: opcode = first word & 0x3f, `tbh` at `0xda5e` indexed by
opcode - 1, opcodes 1..0x2c (0x2d+ panics "Unknown SKU command type").
Unsupported: 7 RegWriteStream (`0x10bea`), 0x0d Jump, 0x1c Call, 0x1d Return.

Ops the kext emits (size = bytes the encoder reserves; cursor at encoder+0x68):

| op | first word | size | kext site | meaning | fw handler |
|----|-----------|------|-----------|---------|-----------|
| 0x01 | 0x101 / 0x201 / 0x801 | 4 | 436c8 / 40e84 / 448f8 | wait, event bits << 8 (compute 1; 2 and 8: TBD which is TA/3D) | 0xdaba |
| 0x18 | 0x40000018 | 4 | 58b50 | End (the encoder's close; returns the stream's address, stored at cmd+useq) | 0x10820 |
| 0x19 | 0x19 / 0x80000019 | 0x20 | 58c1c | timestamp before (bit 31) / after a job; per command type offsets (TA 0x57c..0x5a4); optional, our compute jobs work without | 0xdd8e |
| 0x1f | 0x1f, flag bits 27/28/31 | 0x10 | several | TBD (around TA/compute starts, conditional) | 0xe09c |
| 0x22 | 0x22 | 0x60 | 44554 | **StartTA** | 0xe10e |
| 0x23 | 0x23 | 0x34 | 44678 | **FinalizeTA** | 0xe468 |
| 0x24 | 0x24 | 0x74 | 404e4 | **Start3D** (A10 Start3D is 29 words = 0x74 too) | 0xe756 |
| 0x25 | 0x25 | 0x48 | 405c0 | Finalize3D | 0xeabe |
| 0x26 | 0x26 | 0x48 | 40810 | 3D variant (partial render / store?) TBD | 0xebba |
| 0x27 | 0x27 | 0x34 | 40934 | 3D variant finalize TBD | 0xec62 |
| 0x29 | 0x29 | 0x48 | 43430 | StartCompute (driver verified) | 0xed3a |
| 0x2a | 0x2a | 0x2c | 434c8 | FinalizeCompute (driver verified) | 0xee48 |
| 0x2b / 0x2c | | 0x20 / 0x30 | 14f58 / 12684 | TBD | |

Method check: the kext's StartCompute takes `cmdVA + {0x18, 0x68}` from a
kext constant pair; that is exactly what the working driver writes.

## StartTA (op 0x22, 0x60 bytes), as the kext fills it

`x19` = the firmware command (CPU copy), `w22` = its firmware VA.

| word | value | A10 StartTA equivalent |
|------|-------|-----------------------|
| +0x04 | cmd + 0x3b4: 32-bit register array | w1 regs32 |
| +0x08 | cmd + 0x30: 64-bit register array | w2 regs64 |
| +0x0c | cmd[+0x20] (fw VA) | w3 free list |
| +0x10 | fw VA of a kext object (`[x21+0xdb8]`); the firmware reads its +0xa4/+0xac/+0xb4 | w4 PM slot (+0xa0 mlist, +0xa8 mtile array, +0xb0 vheap table) |
| +0x14 | fw VA of a units block + 4 | w5 units + 4 |
| +0x18 | fw VA (`[x20+0x90]`) | w6 channel |
| +0x1c | cmd[+0xc] | (A10 w7 skip ptr) TBD |
| +0x20..+0x38 | kext TA-object fields (0xda8, byte 0xcd0, 0xdf0, …) | TBD |
| +0x34 | cmd[+0x558] | scheduling token (A10 cmd+0x558) |
| +0x3c / +0x40 | cmd + 0x474 / cmd + 0x56c | TBD |
| +0x4c | cmd[+0x560] | TBD |
| +0x50 | u64 cmd[+0x4] | sequence number (as compute +0x3c) |
| +0x58 | context state + 0x6c | cancel threshold (as compute +0x44) |

The TA command keeps its microsequence address/size at **+0x464 / +0x468**,
as on the A10; the kext reads +0x54c (u64) into FinalizeTA.

## RGX writes (g10p_regmap.py)

**StartTA** (fw 0xe10e), R32 = word +0x04 array, R64 = word +0x08 array:

- R32[0..7] -> 0x14c88, 0x10130, 0x10120, 0x10128, 0x14c78, 0x14c68, 0x14c70, 0x14c80
- R64[0..10] -> 0x10140, 0x14820, 0x14c98, 0x14ca0, 0x10148, 0x10138, 0x10110, 0x10118, 0x14c38, 0x14c30, 0x14c20
- then per unit: 0x11000 = unit index, 0x11850 <- R64[11 + i]
- PM slot (word +0x10): +0xa0/a4 -> 0x14440, +0xa8/ac -> 0x14600, +0xb0/b4 -> 0x145f8
- also 0x10150, 0x10208; kick-ish writes of 1 to 0x14470, 0x14430, 0x14cc8, 0x10100

Rogue correspondence: **0x14c68/70/78/80/88 = A10 0xc08/10/18/20/28 + 0x14060**
(te_mtile1, te_mtile2, te_screen, mtile_stride, te_psg), 0x14c98/0x14ca0 =
0xc38/0xc40 (region header, tail pointers). The PPP registers (A10 0xc78,
0xc88, 0xc98) look moved to 0x10120..0x10130.

**FinalizeTA** (fw 0xe468): 0x14cb0 <- 0x40000000, MMU invalidations at
0x17020, cache flush 0x18030 <- 0x17.

**Start3D** (fw 0xe756):

- R32[0..14] -> 0x15378, 0x15380, 0x15120, 0x15128, 0x15130, 0x15138, 0x15140, 0x15148, 0x16038, 0x11f70, 0x15300, 0x15308, 0x15358, 0x14658, 0x14610
- R64[0..18] -> 0x10008, 0x15368, 0x15370, 0x10018, 0x15108, 0x15100, 0x15110, 0x15020, 0x15048, 0x15320, 0x15310, 0x15318, 0x15328, 0x15330, 0x15338, 0x15340, 0x16040, 0x16048, 0x10038
- per unit: 0x11890 <- R64[19 + i]; 0x15000 = 0..2 with 0x15028 <- 6, 0x1502c <- 0
- kick: 0x10040 <- 1. 0x15378 = A10 0xf18 (isp_mtile_size) + 0x14460.

Finalize3D (0x25) and 0x27 write no RGX directly (calls); 0x26 writes 0x14420 <- 2.

## Next

1. StartTA words +0x1c..+0x4c and the kext TA-object fields behind them; the
   kext's TA command fill (kext 0x44704) for what goes into the register arrays.
2. Start3D (kext 0x404e4) and Finalize3D argument layouts; which of 0x25/0x26/0x27
   a plain render uses.
3. Which wait (0x201 / 0x801) belongs to TA and 3D; the command types and the
   3D command's offsets (useq, scheduling descriptor).
4. Free list and PM structures (A10's carried over?), unit counts of the loops.
5. Name the registers from the A10 slot names (pvr_apple_t8010.c
   geom/frag_job_init) where the shift holds.
