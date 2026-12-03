#!/bin/sh
# Run the G10P v0 tests. Keep the whole suite short and offline.
set -eu
cd "$(dirname "$0")"

# The text tests do not depend on a local Apple table (apple_tables.py).
G10P_APPLE_TABLES=/nonexistent python3 -I test-disasm.py test/proven.txt
G10P_APPLE_TABLES=/nonexistent python3 -I test-disasm.py test/candidate.txt
python3 -I test-kernels.py
python3 -I test-lengths.py
