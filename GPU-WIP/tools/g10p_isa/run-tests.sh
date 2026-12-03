#!/bin/sh
# Run the G10P v0 tests. Keep the whole suite short and offline.
set -eu
cd "$(dirname "$0")"

python3 -I test-disasm.py test/proven.txt
python3 -I test-disasm.py test/candidate.txt
python3 -I test-kernels.py
python3 -I test-lengths.py
