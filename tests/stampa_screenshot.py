"""Stampa gli screenshot dei test nel registro della compilazione (JPEG in base64),
per poterli guardare anche senza scaricare gli artifact.

Uso:  python tests/stampa_screenshot.py cartella
"""
import base64
import io
import os
import sys

from PIL import Image

d = sys.argv[1] if len(sys.argv) > 1 else "shots"
if not os.path.isdir(d):
    sys.exit(0)
for name in sorted(os.listdir(d)):
    if not name.endswith(".png"):
        continue
    buf = io.BytesIO()
    Image.open(os.path.join(d, name)).convert("RGB").save(buf, "JPEG", quality=80)
    print(f"===SHOT {name} {len(buf.getvalue())}===")
    data = base64.b64encode(buf.getvalue()).decode()
    for i in range(0, len(data), 4000):
        print("SHOT>" + data[i:i + 4000])
    print("===FINE===")
