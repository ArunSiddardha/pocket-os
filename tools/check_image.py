#!/usr/bin/env python3
"""Read-only checks for an X4 Pro app image. Never talks to a device.
Usage: check_image.py firmware.bin   (exit 0 = all checks pass)"""
import hashlib, struct, sys

SLOT_LIMIT = 0x640000  # fits both the factory and the CrossPoint table
TAG = b"CROSSPOINT-BOARD-V1:x4pro;"

def check(data):
    errors = []
    if len(data) < 64 or data[0] != 0xE9:
        return ["not an ESP app image"], {}
    count, chip, hashed = data[1], struct.unpack_from("<H", data, 12)[0], data[23]
    pos, xor = 24, 0xEF
    segments = []
    for _ in range(count):
        if pos + 8 > len(data):
            return ["truncated segment header"], {}
        addr, size = struct.unpack_from("<II", data, pos)
        pos += 8
        if pos + size > len(data):
            return ["truncated segment"], {}
        for b in data[pos:pos + size]:
            xor ^= b
        segments.append((hex(addr), size))
        pos += size
    end = (pos + 16) & ~15
    total = end + (32 if hashed else 0)
    if len(data) != total:
        errors.append(f"size {len(data)} but expected {total}")
    elif data[end - 1] != xor:
        errors.append("checksum mismatch")
    if not hashed:
        errors.append("no appended SHA-256")
    elif hashlib.sha256(data[:end]).digest() != data[end:end + 32]:
        errors.append("appended SHA-256 mismatch")
    if chip != 9:
        errors.append(f"chip id {chip}, expected 9 (ESP32-S3)")
    if TAG not in data:
        errors.append("x4pro board tag missing")
    if len(data) > SLOT_LIMIT:
        errors.append("too big for the smaller slot size")
    return errors, {"size": len(data), "chip": chip, "segments": segments,
                    "sha256": hashlib.sha256(data).hexdigest(),
                    "slot_use": f"{len(data) / SLOT_LIMIT:.1%} of 0x640000"}

if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    errs, info = check(open(sys.argv[1], "rb").read())
    for k, v in info.items():
        print(f"{k}: {v}")
    print("FAIL: " + "; ".join(errs) if errs else "PASS")
    sys.exit(bool(errs))
