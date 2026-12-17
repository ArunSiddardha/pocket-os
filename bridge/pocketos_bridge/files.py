"""Files for the reader: whatever is dropped in the Pocket Files folder."""
import functools
import hashlib
import re
import shutil
import subprocess
import threading
from collections import Counter
from pathlib import Path

from . import config

READY = {".epub", ".txt", ".md", ".xtc", ".xtch", ".bmp"}        # the reader opens these itself
CONVERT = {".doc", ".docx", ".rtf", ".odt", ".html", ".htm"}   # macOS turns these into text
UPDATE = ".bin"      # a new version of the reader's software, installed from CrossPoint
MAX_SIZE = 200 * 1024 * 1024


def _safe_name(name: str) -> str:
    """A name FAT accepts, at most 100 bytes long."""
    stem, suffix = Path(name).stem, Path(name).suffix.lower()
    stem = re.sub(r'[\x00-\x1f<>:"/\\|?*~\s]+', " ", stem).strip(" .") or "File"
    while len(stem.encode()) > 100 - len(suffix):
        stem = stem[:-1].rstrip(" .")
    return stem + suffix


@functools.lru_cache(maxsize=32)
def _whole_update(f: Path, mtime_ns: int, size: int) -> bool:
    """A complete image for this reader: ESP32-S3, the X4 Pro tag, and the checksum at its end. Nothing else is offered."""
    if size > 0x640000:
        return False
    d = f.read_bytes()
    return (len(d) > 64 and d[0] == 0xE9 and d[12] == 9 and b"CROSSPOINT-BOARD-V1:x4pro;" in d
            and hashlib.sha256(d[:-32]).digest() == d[-32:])


def is_update(f: Path) -> bool:
    st = f.stat()
    return f.suffix.lower() == UPDATE and _whole_update(f, st.st_mtime_ns, st.st_size)


@functools.lru_cache(maxsize=32)
def _version(f: Path, mtime_ns: int, size: int) -> tuple:
    got = re.findall(rb"Pocket OS (\d{1,3})\.(\d{1,3})\.(\d{1,3})\0", f.read_bytes())
    return tuple(int(n) for n in got[0]) if len(set(got)) == 1 else ()


def newest_update() -> dict | None:
    """The highest Pocket OS version in Pocket Files. Other software for the reader is never offered as an update."""
    best = None
    try:
        for f in config.FILES.glob("*" + UPDATE):
            if f.is_symlink() or not is_update(f):
                continue
            st = f.stat()
            v = _version(f, st.st_mtime_ns, st.st_size)
            if v and (not best or v > best[0]):
                best = (v, {"version": ".".join(map(str, v)), "id": _id(f.name), "size": st.st_size})
    except OSError:
        return None
    return best and best[1]


def _id(name: str) -> str:
    return hashlib.sha256(name.encode()).hexdigest()[:12]


class NotReady(Exception):
    pass


_converting = threading.Lock()


def _text_file(f: Path, st) -> Path:
    return config.DATA / "converted" / f"{_id(f.name)}-{st.st_mtime_ns}-{st.st_size}.txt"


def _convert(jobs: list) -> None:
    """Makes each document's text once. An empty result marks a document without text."""
    with _converting:
        for f, out in jobs:
            if out.exists():
                continue
            out.parent.mkdir(parents=True, exist_ok=True)
            part = out.with_suffix(".part")
            try:
                r = subprocess.run(["/usr/bin/textutil", "-noload", "-convert", "txt", "-encoding", "UTF-8", "-stdout", str(f)],
                                   capture_output=True, timeout=120, stdin=subprocess.DEVNULL)
                part.write_bytes(r.stdout if r.returncode == 0 and r.stdout.strip() else b"")
                part.replace(out)
                for old in out.parent.glob(out.name.split("-")[0] + "-*.txt"):
                    if old != out:
                        old.unlink(missing_ok=True)     # the text of an earlier version
            except (OSError, subprocess.TimeoutExpired):
                pass


def listing(wait: float = 4) -> list:
    """Newest first. Documents are turned into text in the background; `wait` is how long to give that."""
    out, jobs = [], []
    try:
        entries = sorted(config.FILES.iterdir())
    except OSError:
        return []
    for f in entries:
        ext = f.suffix.lower()
        try:
            if f.name.startswith(".") or f.is_symlink() or not f.is_file() or not (ext in READY | CONVERT or is_update(f)):
                continue
            st = f.stat()
        except OSError:
            continue        # removed a moment ago
        if not 0 < st.st_size <= MAX_SIZE:
            continue
        name = _safe_name(f.name if ext not in CONVERT else f.stem + ".txt")
        item = {"id": _id(f.name), "name": name, "size": st.st_size, "path": f, "mtime": st.st_mtime, "exact": f.name == name}
        if ext in CONVERT:
            item["path"] = _text_file(f, st)
            if not item["path"].exists():
                jobs.append((f, item["path"]))
        out.append(item)
    if jobs:
        t = threading.Thread(target=_convert, args=(jobs,), daemon=True, name="convert")
        t.start()
        t.join(wait)
    names = Counter(x["name"].casefold() for x in out)
    for x in out:
        if names[x["name"].casefold()] > 1 and not x["exact"]:      # a.docx next to a.txt
            p = Path(x["name"])
            x["name"] = _safe_name(f"{p.stem[:60]} {x['id'][:4]}{p.suffix}")
        try:
            x["size"] = x["path"].stat().st_size
        except OSError:
            x["size"] = 0       # not ready yet
    out.sort(key=lambda x: x["mtime"], reverse=True)
    return out[:200]


def fetch(fid: str) -> tuple[str, Path] | None:
    f = next((x for x in listing() if x["id"] == fid), None)
    if not f:
        return None
    if not f["path"].exists():
        raise NotReady
    return (f["name"], f["path"]) if f["size"] else None


def add(source: Path) -> str:
    if source.suffix.lower() == UPDATE and not is_update(source):
        raise ValueError("This is not a whole update for the X4 Pro.")
    if source.suffix.lower() not in READY | CONVERT | {UPDATE}:
        raise ValueError("The reader cannot open " + (source.suffix or "this kind of file") + ".")
    config.FILES.mkdir(parents=True, exist_ok=True)
    target = config.FILES / source.name
    n = 2
    while target.exists():
        target = config.FILES / f"{source.stem} {n}{source.suffix}"
        n += 1
    shutil.copyfile(source, target)
    return target.name


def size_label(n: int) -> str:
    return "" if not n else f"{n / 1048576:.1f} MB" if n >= 1048576 else f"{max(1, n // 1024)} KB"
