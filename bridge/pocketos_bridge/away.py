"""Reaching this Mac from outside the home network.

Tailscale Funnel carries the bytes from the internet to a port that only this Mac can open. It cannot read them: the
encryption runs from the reader to this service, with the same private certificate authority as at home. What may be
done from outside is decided in app.py. `pocketctl away on` switches it on."""
import json
import re
import subprocess
import threading
import time

from . import config

PUBLIC_PORT = 443
WRONG = 20      # wrong tokens a minute, from everyone together, before the rest are turned away


class AwayError(Exception):
    pass


def _file():
    return config.DATA / "away.json"


def settings() -> dict:
    try:
        d = json.loads(_file().read_text())
        return {"on": bool(d.get("on")), "host": str(d.get("host") or ""), "chat": bool(d.get("chat"))}
    except (OSError, ValueError, AttributeError):
        return {"on": False, "host": "", "chat": False}


def save(**change) -> dict:
    config.ensure_data()
    d = {**settings(), **change}
    part = _file().with_suffix(".part")
    part.write_text(json.dumps(d))
    part.replace(_file())
    return d


def host() -> str:
    """The name to use from outside, or nothing while it is off."""
    s = settings()
    return s["host"] if s["on"] else ""


def _tailscale(*args, timeout: float = 30) -> str:
    try:
        r = subprocess.run([config.TAILSCALE, *args], capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise AwayError("Tailscale does not answer. Open it on the Mac and try again.") from e
    if r.returncode:
        raise AwayError((r.stderr or r.stdout).strip()[:400] or "Tailscale could not do this.")
    return r.stdout


def name() -> str:
    d = json.loads(_tailscale("status", "--json"))
    got = str((d.get("Self") or {}).get("DNSName") or "").rstrip(".").lower()
    if d.get("BackendState") != "Running" or not re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)*\.ts\.net", got):
        raise AwayError("Tailscale is not connected on this Mac.")
    return got


def _ours(d: dict) -> bool:
    return (d.get("TCP") or {}).get(str(PUBLIC_PORT), {}).get("TCPForward") == f"127.0.0.1:{config.AWAY_PORT}"


def _serving() -> dict:
    return json.loads(_tailscale("funnel", "status", "--json") or "{}") or {}


def open_up() -> str:
    """Asks Tailscale to pass the public port on, and returns the public name."""
    got, now = name(), _serving()
    if str(PUBLIC_PORT) in (now.get("TCP") or {}) and not _ours(now):
        raise AwayError("Something else already uses this Mac's public port, so it was left alone.")
    _tailscale("funnel", "--bg", "--yes", f"--tcp={PUBLIC_PORT}", f"tcp://127.0.0.1:{config.AWAY_PORT}")
    return got


def close() -> None:
    if _ours(_serving()):
        _tailscale("funnel", f"--tcp={PUBLIC_PORT}", "off")


def public() -> bool:
    """Whether Tailscale passes the port on right now."""
    d = _serving()
    return _ours(d) and any(d.get("AllowFunnel", {}).values())


class Limit:
    """Counts wrong tokens. A right one always passes."""

    def __init__(self):
        self._lock, self._times = threading.Lock(), []

    def wrong(self) -> bool:
        """Notes one, and says whether there have been too many."""
        now = time.monotonic()
        with self._lock:
            self._times = [t for t in self._times if now - t < 60][-WRONG:] + [now]
            return len(self._times) > WRONG
