#!/usr/bin/env python3
"""Describe a full flash dump offline. Prints no NVS contents.
Usage: inspect_dump.py full.bin [official.bin ...]"""
import hashlib, struct, sys
d = open(sys.argv[1], "rb").read()
refs = {hashlib.sha256(open(p, "rb").read()).hexdigest(): p for p in sys.argv[2:]}
def image(o, limit):
    if d[o] != 0xE9: return None
    n, pos = d[o + 1], o + 24
    for _ in range(n):
        pos += 8 + struct.unpack_from("<I", d, pos + 4)[0]
        if pos > o + limit: return None
    end = o + ((pos - o + 16) & ~15)
    ok = d[o + 23] and hashlib.sha256(d[o:end]).digest() == d[end:end + 32]
    return d[o:end + (32 if d[o + 23] else 0)], bool(ok)
for name, o, lim in (("bootloader", 0, 0x8000), ("app0", 0x10000, 0x7E0000), ("app1", 0x7F0000, 0x7E0000)):
    r = image(o, lim)
    if not r:
        blank = d[o:o + lim].count(0xFF) == lim
        print(name, "blank" if blank else "no valid image"); continue
    b, ok = r; h = hashlib.sha256(b).hexdigest()
    desc = b[32:32 + 256]
    s = lambda a, n: desc[a:a + n].split(b"\0")[0].decode("latin1")
    print(f"{name}: size {len(b)} sha_ok {ok} sha256 {h}")
    if name != "bootloader":
        i = b.find(b"CROSSPOINT-BOARD-V1:")
        tag = b[i:i + 40].split(b";")[0].decode("latin1") if i >= 0 else None
        print(f"   project={s(48,32)!r} version={s(16,32)!r} built={s(96,16)} {s(80,16)} idf={s(112,32)} tag={tag} matches={refs.get(h)}")
