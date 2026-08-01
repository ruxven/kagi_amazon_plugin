#!/usr/bin/env bash
# Build the installable calibre plugin zip from the source directory.
# Usage: ./build_plugin.sh
set -euo pipefail

cd "$(dirname "$0")"

SRC="kagi_amazon_plugin"
OUT="kagi_amazon_plugin.zip"
FILES=("__init__.py" "kagi.py" "plugin-import-name-kagi_amazon.txt")

rm -f "$OUT"
python3 - "$OUT" "${FILES[@]}" <<'EOF'
import sys, zipfile, os

out, files = sys.argv[1], sys.argv[2:]
src = 'kagi_amazon_plugin'
with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
    for f in files:
        p = os.path.join(src, f)
        if not os.path.exists(p):
            raise SystemExit('missing file: %s' % p)
        z.write(p, f)
print('built %s (%d bytes)' % (out, os.path.getsize(out)))
EOF
