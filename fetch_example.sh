#!/usr/bin/env bash
set -Eeuo pipefail
# Download exactly the upstream example from the official Kodi development tutorial.
# It is GPL-3.0 and is not bundled into the AIRx app or installed automatically.
KIT="$(cd -- "$(dirname -- "$0")" && pwd)"
WORK=$(mktemp -d); trap 'rm -rf "$WORK"' EXIT
PIN=8c7ac5e1a77f2559c6bcfc36f941f1fbb89d4a80
git clone https://github.com/romanvm/plugin.video.example.git "$WORK/example"
git -C "$WORK/example" checkout --detach "$PIN"
git -C "$WORK/example" archive --format=zip --prefix=plugin.video.example/ -o "$KIT/tests/plugin.video.example-3.0.2.zip" "$PIN"
python3 - "$KIT/tests/plugin.video.example-3.0.2.zip" <<'PY'
import sys,zipfile,json,xml.etree.ElementTree as ET
with zipfile.ZipFile(sys.argv[1]) as z:
    assert z.testzip() is None
    base='plugin.video.example/'
    manifest=ET.fromstring(z.read(base+'addon.xml'))
    assert manifest.attrib['id']=='plugin.video.example' and manifest.attrib['version']=='3.0.2'
    rows=json.loads(z.read(base+'movies.json'))
    items=[m for row in rows for m in row['movies']]
    assert len(rows)==3 and len(items)==9
    assert len({m['url'] for m in items})==9
    compile(z.read(base+'main.py'), 'upstream main.py', 'exec')
    print('Actual upstream package validated: 3 genres, 9 titles, Python syntax valid. Native execution remains a device test.')
PY
echo "Example ZIP saved to $KIT/tests/plugin.video.example-3.0.2.zip"
python3 "$KIT/tests/simulate_example.py" "$KIT/tests/plugin.video.example-3.0.2.zip"
