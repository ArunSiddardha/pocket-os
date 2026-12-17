"""Paths and settings. An environment variable comes first, then data/settings.json, then the default.

settings.json holds what only some Macs have, all optional: hub_url, hub_token_file, fj, library, claude."""
import json
import os
import shutil
import socket
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("POCKETOS_DATA", ROOT / "data"))


def _settings() -> dict:
    try:
        got = json.loads((DATA / "settings.json").read_text())
    except FileNotFoundError:
        return {}
    if not isinstance(got, dict):
        raise ValueError("data/settings.json must hold one JSON object")
    return got


_set = _settings()
# The Hub is a private service that adds a calendar, goals and full control of Claude chats. Without it these are left out.
HUB_URL = os.environ.get("POCKETOS_HUB_URL", _set.get("hub_url", "http://127.0.0.1:8790"))
HUB_TOKEN_FILE = os.environ.get("POCKETOS_HUB_TOKEN_FILE", _set.get("hub_token_file", ""))      # empty: no Hub
FJ = os.environ.get("POCKETOS_FJ", _set.get("fj", ""))          # a job manager; empty: AI requests start directly
PROJECTS = Path(os.environ.get("POCKETOS_CLAUDE_PROJECTS", Path.home() / ".claude/projects"))
CLAUDE = os.environ.get("POCKETOS_CLAUDE", _set.get("claude") or shutil.which("claude") or str(Path.home() / ".local/bin/claude"))
LIBRARY = Path(os.environ.get("POCKETOS_LIBRARY", _set.get("library", DATA / "library")))       # Markdown articles
FILES = Path(os.environ.get("POCKETOS_FILES", Path.home() / "Pocket Files"))   # drop a book here, open it on the reader
OSASCRIPT = os.environ.get("POCKETOS_OSASCRIPT", "/usr/bin/osascript")
SPOTIFY = (Path("/Applications/Spotify.app"), Path.home() / "Applications/Spotify.app")
PORT = int(os.environ.get("POCKETOS_PORT", "8791"))
AWAY_PORT = int(os.environ.get("POCKETOS_AWAY_PORT", "8794"))      # on this Mac only; Tailscale brings the internet to it
TAILSCALE = os.environ.get("POCKETOS_TAILSCALE", "/Applications/Tailscale.app/Contents/MacOS/Tailscale")
DISCOVERY_PORT = int(os.environ.get("POCKETOS_DISCOVERY_PORT", "8792"))


def lan_ip() -> str:
    """Address of the interface used for the local network. Sends no packets."""
    forced = os.environ.get("POCKETOS_BIND")
    if forced:
        return forced
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.168.255.255", 9))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def ensure_data() -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    os.chmod(DATA, 0o700)
