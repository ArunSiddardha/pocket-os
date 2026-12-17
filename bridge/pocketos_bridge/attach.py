"""Types a message into a background chat that is open on this Mac, through `claude attach`.

Such a chat takes messages only in its own window. This opens that window the way a person would, and the chat keeps running.
Nothing is typed unless the chat is idle: while it asks for permission, Enter could approve something."""
import fcntl
import json
import os
import pty
import select
import signal
import struct
import subprocess
import termios
import threading
import time
from pathlib import Path

from . import config

ARRIVE = 20     # seconds for the message to show up in the chat's record
_one = threading.Lock()


class NotSent(Exception):
    pass


def _record(sid: str) -> Path | None:
    return next(config.PROJECTS.glob(f"*/{sid}.jsonl"), None)


def _said(entry: dict) -> str:
    c = (entry.get("message") or {}).get("content")
    if isinstance(c, list):
        c = "\n".join(b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text")
    return " ".join(str(c or "").split())


def _arrived(record: Path, start: int, text: str) -> bool:
    with open(record, "rb") as f:
        f.seek(start)
        for line in f.read().splitlines():
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if isinstance(e, dict) and e.get("type") == "user" and _said(e) == " ".join(text.split()):
                return True
    return False


def _drain(fd: int, still: float, limit: float) -> bytes:
    """Reads the window until it has been still for `still` seconds."""
    out, end = b"", time.monotonic() + limit
    while time.monotonic() < end:
        if not select.select([fd], [], [], still if out else max(0.05, end - time.monotonic()))[0]:
            break
        try:
            got = os.read(fd, 65536)
        except OSError:
            break
        if not got:
            break
        out += got
    return out


def send(sid: str, text: str, idle) -> None:
    """Returns once the chat's own record holds the message. `idle()` says whether the chat is waiting for a new message."""
    text = "".join(c for c in text if c == "\n" or c.isprintable()).strip()
    if not text or text[0] in "/!#":
        raise NotSent("A message cannot start with / ! or # here.")
    record = _record(sid)
    if not record:
        raise NotSent("The Mac has no record of this chat.")
    with _one:
        me, window = pty.openpty()
        fcntl.ioctl(window, termios.TIOCSWINSZ, struct.pack("HHHH", 50, 160, 0, 0))
        try:
            p = subprocess.Popen([config.CLAUDE, "attach", sid[:8]], stdin=window, stdout=window, stderr=window,
                                 start_new_session=True, env={**os.environ, "TERM": "xterm-256color"})
        finally:
            os.close(window)
        try:
            if not _drain(me, 0.8, 15) or p.poll() is not None:
                raise NotSent("The chat did not open on the Mac.")
            if not idle():
                raise NotSent("The chat became busy. Try again in a moment.")
            start = record.stat().st_size
            os.write(me, b"\x1b[200~" + text.encode() + b"\x1b[201~")
            _drain(me, 0.3, 3)
            if not idle():      # a question may have come up meanwhile, and Enter would answer it
                raise NotSent("The chat became busy. The text is in its box on the Mac, not sent.")
            os.write(me, b"\r")
            end = time.monotonic() + ARRIVE
            while time.monotonic() < end:
                _drain(me, 0.1, 0.3)
                if _arrived(record, start, text):
                    return
            raise NotSent("The message may not have arrived. Look at the chat before you try again.")
        finally:
            try:
                os.killpg(p.pid, signal.SIGTERM)       # closes this window only; the chat belongs to another process
                p.wait(3)
            except (OSError, subprocess.TimeoutExpired):
                p.kill()
            os.close(me)
