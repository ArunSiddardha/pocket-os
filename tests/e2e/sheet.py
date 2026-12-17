"""sheet.py OUT.png A.png B.png ...   puts screenshots side by side."""
import subprocess, sys
from PIL import Image
ims = [Image.open(p).convert("L") for p in sys.argv[2:]]
w = sum(i.width for i in ims) + 20 * (len(ims) - 1)
s = Image.new("L", (w, max(i.height for i in ims)), 128)
x = 0
for i in ims:
    s.paste(i, (x, 0)); x += i.width + 20
s.save(sys.argv[1])
