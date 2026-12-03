#!/usr/bin/env python3
# Copyright 2026 the iPhOmarchy GPU tooling authors
# SPDX-License-Identifier: MIT
"""Apple-derived lengths must give every device-proven form its proven size."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lengths  # noqa: E402

CASES = [
    ('d2001234567800000000', 6),      # mov imm32
    ('e2001004', 4),                  # get_sr
    ('0509040600c03200', 8),          # load
    ('c511084101f0f200', 8),          # store
    ('0e08014211000000', 6),          # iadd (bit 47 clear -> short form)
    ('0e10038a1100', 6),              # iadd
    ('3800', 2), ('3801', 2),         # wait
    ('0801', 2), ('8800', 2),         # stop, stop_alt
    ('01194380', 4), ('41010080', 4), # st_var, no_var
    ('20c096000000', 6),              # jmp_exec_none
    ('0000', 2),                      # padding
]
bad = [(h, n, lengths.length_of_bytes(bytes.fromhex(h))) for h, n in CASES
       if lengths.length_of_bytes(bytes.fromhex(h)) != n]
for h, n, got in bad:
    print(f'{h}: expected {n}, got {got}')
print('Fail.' if bad else 'Pass.')
sys.exit(1 if bad else 0)
