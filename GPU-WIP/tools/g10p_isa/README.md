# g10p_isa — a data-driven G10P (Apple A11) shader assembler/disassembler

Version 0, 2026-12-03. Offline: no device time was used.

`G10P.xml` is an ISA description in the format of Mesa's
`src/asahi/isa/AGX2.xml` (MIT, Valve). `isa.py` is Mesa's loader (MIT),
`disasm.py` and `asm.py` are the G10P decoder and encoder. Both read the XML;
nothing about instruction layout is hard-coded outside it except the small
set of operand-kind packers in `asm.py`.

## What is modelled (all device-proven unless noted)

| Form | Bytes | Bytes as stored | Evidence |
|---|---|---|---|
| `mov rD, imm32` (`d2`) | 6 | `d2 DD ii ii ii ii` | 14Lr–14Lz |
| `get_sr rD, SR` | 4 | `62 DD SS XX` (bit 7 hint) | 14Lu; bit 7 corpus |
| `load rD, [rB:rB+1 + rO*4]` | 8 | `05 ... c0 12 00` | 14Lx/Ly/Lz |
| `store rS, [rB:rB+1 + rO*4]` | 8 | `45 ... d0 12 00` | 14Lx/Lz |
| `iadd rD, srcA, srcB` | 6 | `0e DD AA BB 11 00` | 14Lx/Lz |
| `shiftadd rD, rS, rS` (`rS + rS<<1`) | 6 | `0e DD C2 C2 15 01` | 14Lz |
| `wait` | 2 | `38 00` | 14L* |
| `stop` | 2 | `08 01` | 14L* |

Also modelled, with lower evidence:

- `get_sr` with bit 7 set (`e2`), seen throughout Apple's compute corpus.
- `stop_alt` (`88 00`), the G13 stop value, seen in the corpus.
- The AGX memory operator set beyond the proven `x` mask (`xy`, `xyzw`), and
  the G13 `wait b` group. These are *candidate*: the bits are laid out by the
  proven memory format, but those exact combinations were not run.

The 12-byte Apple kernel ending (`00de 0000 0080`, `0141 8000`, `stop`) is
not decoded. The 6-byte and 4-byte parts appear as unknown halfwords; this is
deliberate, because their instruction boundaries are still open
(HANDOVER.md §4).

## Usage

Everything works with `python3 -I` (the scripts put their own directory on
`sys.path`):

```
./disasm.py kernel.bin            # hex dump + text, exits 1 on unknown bits
./asm.py kernel.asm               # text -> raw bytes on stdout
./roundtrip.py kernel.bin         # decode -> encode, byte-exact check
./run-tests.sh                    # both test files + byte-exact kernels
```

Text format is Mesa's: `mov r2, 536870912`, `load r1, dr2, r0.sx, i32, x, a`,
`iadd r1, 1, r1`, `wait a`, `.hword 0x00de`.

Register model (Mesa numbering): `rN` is a 32-bit register; the 16-bit halves
are 2N/2N+1. `drN` is the 64-bit pair rN:rN+1. In `d2`, `get_sr` and the iadd
destination the field counts a 32-bit register number or a 16-bit half index
exactly as the device proved; the memory fields follow AGX2 unchanged.

## Tests

- `test/proven.txt` — every device-proven form, plus the Apple ending words.
- `test/candidate.txt` — corpus/candidate field combinations.
- `test-kernels.py` — builds the 130-byte `in + 1` and 140-byte `3*in + 5`
  kernels from hand-written text, cross-checks against
  `tools/g10p_asm.py`, and round-trips both.

Current result: both kernels assemble byte-for-byte, round-trip byte-exact,
and no unexpected bits are set.

## Deliberate omissions / next work

- The length rule beyond these forms. V0 fixes the proven lengths; it does
  not claim that every `0x45`/`0x05` is 8 bytes, only that the proven form is.
- The iadd modifier word (`0x0011`, `0x0115`) is modelled as an exact word,
  not decoded. The source-byte type bits use AGX hint names (`$`, `^`) as
  placeholders; their meaning is unverified.
- `coherent1` on stores is what the proven bytes contain; whether it is
  required (or what bit 44 means on G10P) is open.
- Branches, imad/fadd/fmul/fma, compare/select, 64-bit ALU, threadgroup
  memory, barriers, atomics and texture/sampler instructions are not in the
  XML yet.
- The corpus round-trip requirement is not met yet: only the two §3 kernels
  have been tested.
