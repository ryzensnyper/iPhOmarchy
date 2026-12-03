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
| `wait` | 2 | `38 00` | 14L*; group bits 9:11 corpus |
| `stop` | 2 | `08 01` | 14L* |

Also modelled, with lower evidence:

- `get_sr` with bit 7 set (`e2`), seen throughout Apple's compute corpus.
- `stop_alt` (`88 00`), the G13 stop value, seen in the corpus.
- The AGX memory operator set beyond the proven `x` mask (`xy`, `xyzw`), and
  the G13 `wait b` group. These are *candidate*: the bits are laid out by the
  proven memory format, but those exact combinations were not run.
- 16-bit memory register lists (`r0l_r0h_...`): the decoder prints them for
  `i8`/`i16` vector accesses in Apple's drivers; the encoder accepts them.

The 12-byte Apple kernel ending (`00de 0000 0080`, `0141 8000`, `stop`) is
not decoded. The 6-byte and 4-byte parts appear as unknown halfwords; this is
deliberate, because their instruction boundaries are still open
(HANDOVER.md §4).

## Lengths beyond the XML: `lengths.py`

The XML describes encodings; `lengths.py` is the single source of truth for
how far the walker advances when no XML form matches. Its rules carry their
evidence level in comments. The headline: **G10P is not a uniform 6-byte
ISA**. The device proved 8-byte memory, 4-byte `get_sr` and 2-byte
terminators, and the fallback for unmodelled opcodes is 6 bytes, matching
G13's ALU sizes (`applegpu.py` descriptor table, read as data).

## Corpus tools

```
./retile.py CORPUS_DIR [--json OUT]   # tile every object, report coverage
./test-corpus.py CORPUS_DIR           # tiling + disasm->asm byte-exactness
```

A corpus directory holds raw code blobs (`*.bin`) or iOS Mach-O GPU objects
(`*.g10p-o`, `__TEXT,__text` is used). Apple code stays in local scratch;
nothing is written or uploaded. Run over the 14 extracted iOS 16 compute
kernels and the 94 driver kernels in `ds-g10p`:

- every object tiles from word 0 to the end (108/108);
- disassemble → assemble reproduces every byte (108/108);
- branch words start an instruction everywhere they appear, and their
  targets land on one for the overwhelming majority of the zero-offset
  `jmp_exec_none` idiom; the non-zero offsets are still being pinned down
  (the offset word position differs between the two corpora, which is
  unresolved — see `kb/A11-GPU-G10P-ISA.md`).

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

- The iadd modifier word (`0x0011`, `0x0115`) is modelled as an exact word,
  not decoded. The source-byte type bits use AGX hint names (`$`, `^`) as
  placeholders; their meaning is unverified.
- `coherent1` on stores is what the proven bytes contain; whether it is
  required (or what bit 44 means on G10P) is open.
- Branch encodings (offset word position, 4- vs 6-byte forms) are the active
  open question; `jmp_exec_none`'s zero-offset idiom works, the rest is being
  pinned down against both corpora.
- XML forms whose opcode matches but which set undescribed bits fall back to
  `.hword` (a handful of load/store forms in the driver corpus; see the
  `unk`/`.hword` counts in `retile.py` output).
- imad/fadd/fmul/fma, compare/select, 64-bit ALU, threadgroup memory,
  barriers, atomics and texture/sampler instructions are not in the XML yet.
