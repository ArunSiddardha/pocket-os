"""The queue, the playlists and other devices. The Mac app does not tell them, so this asks Spotify itself, with the user's own sign-in.

The sign-in can look at the player and the playlists, and control playback. It cannot change playlists or the account. Playing on this Mac goes through the Mac app, which is faster. `pocketctl spotify CLIENT_ID` sets it up."""
import base64
import hashlib
import json
import os
import re
import secrets
import threading
import time
import urllib.parse
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, HTTPServer

import httpx

from . import config
from .textfmt import plain

ACCOUNTS = "https://accounts.spotify.com"
API = "https://api.spotify.com/v1"
CONTROL = "user-modify-playback-state"
SCOPE = CONTROL + " user-read-playback-state user-read-currently-playing playlist-read-private playlist-read-collaborative"
PAGE = 50
MOST = 200        # songs shown of one playlist
PORT = 8793
REDIRECT = f"http://127.0.0.1:{PORT}/callback"
SONG = re.compile(r"spotify:(track|episode):[A-Za-z0-9]{22}")
_lock = threading.Lock()
_http = httpx.Client(timeout=6)      # kept open, so most questions skip the handshake


class SpotifyError(Exception):
    pass


class Gone(SpotifyError):
    """The chosen device has been switched off or has left."""


def _file():
    return config.DATA / "spotify.json"


def _save(d: dict) -> None:
    config.ensure_data()
    part = _file().with_suffix(".part")
    fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(d, f)
    part.replace(_file())


def _ask_token(client: str, old: str, scope: str = "", **form) -> dict:
    try:
        r = httpx.post(ACCOUNTS + "/api/token", data={"client_id": client, **form}, timeout=8)
    except httpx.HTTPError as e:
        raise SpotifyError("Spotify cannot be reached from the Mac.") from e
    if r.status_code == 400 or r.status_code == 401:
        raise SpotifyError("The Spotify sign-in has ended. Connect it again on the Mac.")
    if r.status_code != 200:
        raise SpotifyError("Spotify is not answering. Try again in a moment.")
    d = r.json()
    got = {"client": client, "access": d["access_token"], "refresh": d.get("refresh_token") or old,
           "until": time.time() + d.get("expires_in", 3600) - 60, "scope": d.get("scope") or scope}
    _save(got)
    return got


def _token(fresh: bool = False) -> str:
    with _lock:
        try:
            d = json.loads(_file().read_text())
        except (OSError, ValueError):
            raise SpotifyError("This needs a Spotify sign-in, once, on the Mac.")
        if fresh or d["until"] < time.time():
            d = _ask_token(d["client"], d["refresh"], d.get("scope", ""), grant_type="refresh_token", refresh_token=d["refresh"])
        return d["access"]


def can_control() -> bool:
    try:
        return CONTROL in json.loads(_file().read_text()).get("scope", "").split()
    except (OSError, ValueError):
        return False


def _ask(method: str, path: str, params: dict | None = None, body: dict | None = None):
    for fresh in (False, True):
        try:
            r = _http.request(method, API + path, params=params, json=body, headers={"Authorization": "Bearer " + _token(fresh)})
        except httpx.HTTPError as e:
            raise SpotifyError("Spotify cannot be reached from the Mac.") from e
        if r.status_code != 401:
            break
    return r


def _get(path: str, **params) -> dict | None:
    """Spotify's answer, or None for something this sign-in may not see."""
    r = _ask("GET", path, params)
    if r.status_code == 204:
        return {}
    if r.status_code in (403, 404):
        return None
    if r.status_code == 429:
        raise SpotifyError("Spotify asks to wait a little. Try again in a minute.")
    if r.status_code != 200:
        raise SpotifyError("Spotify is not answering. Try again in a moment.")
    return r.json()


def _name(text: str) -> str:
    """Without emoji, which the reader's fonts do not have."""
    return " ".join(plain(text).split())[:120] or "Untitled"


def _song(t: dict) -> dict:
    by = ", ".join(a["name"] for a in t.get("artists") or [] if a.get("name")) or (t.get("show") or {}).get("name", "")
    return {"title": _name(t["name"]), "artist": _name(by)}


def player() -> dict:
    """What plays and where, or {} when no device is in use."""
    return _get("/me/player", additional_types="track,episode") or {}


def devices() -> list:
    """Devices that are on now and accept control."""
    got = _get("/me/player/devices")
    if got is None:
        raise SpotifyError("Spotify does not show this account's devices.")
    return [d for d in got.get("devices") or [] if d.get("id") and not d.get("is_restricted")]


def tell(method: str, what: str, device: str = "", body: dict | None = None, **params) -> None:
    """One change to the player, on `device` when given."""
    if not can_control():
        raise SpotifyError("Connect Spotify again on the Mac, once, to play on other devices.")
    r = _ask(method, "/me/player" + what, {**params, **({"device_id": device} if device else {})}, body)
    if r.status_code in (200, 202, 204):
        return
    if r.status_code == 404:
        raise Gone("That device is no longer available. Choose another.")
    if r.status_code == 403:
        raise SpotifyError("Spotify needs Premium for this." if "PREMIUM" in r.text else "That device does not allow this now.")
    if r.status_code == 429:
        raise SpotifyError("Spotify asks to wait a little. Try again in a minute.")
    raise SpotifyError("Spotify is not answering. Try again in a moment.")


def queue() -> list:
    d = _get("/me/player/queue")
    if d is None:
        raise SpotifyError("Spotify does not show this account's queue. It needs Premium.")
    return [{"uri": t["uri"] if SONG.fullmatch(t.get("uri") or "") else "", **_song(t)}
            for t in d.get("queue") or [] if t and t.get("name")][:20]


def playlists() -> list:
    out = []
    while len(out) < MOST:
        d = _get("/me/playlists", limit=PAGE, offset=len(out))
        if d is None:
            raise SpotifyError("Spotify does not show this account's playlists.")
        got = d.get("items") or []
        out += got
        if not got or not d.get("next"):
            break
    return [{"id": p["id"], "name": _name(p.get("name") or ""), "count": (p.get("items") or p.get("tracks") or {}).get("total")}
            for p in out if p and p.get("id")]


def songs(playlist: str) -> tuple[list, str]:
    """The songs, and a note when some or all are not shown."""
    page = lambda at: _get(f"/playlists/{playlist}/items", limit=PAGE, offset=at)
    first = page(0)
    if first is None:
        return [], "Spotify shows songs only for playlists you made. This one can still be played."
    total = first.get("total") or 0
    with ThreadPoolExecutor(3) as pool:     # the other pages together, so a long playlist takes two waits and not four
        rest = list(pool.map(page, range(PAGE, min(total, MOST), PAGE)))
    out = []
    for d in (first, *rest):
        for x in (d or {}).get("items") or []:
            t = (x or {}).get("item") or (x or {}).get("track")
            if t and t.get("name") and SONG.fullmatch(t.get("uri") or ""):
                out.append({"uri": t["uri"], **_song(t)})
    return out, f"These are the first {MOST} of {total} songs." if total > MOST else ""


def sign_in(client: str, wait: float = 300) -> None:
    """Opens Spotify's own sign-in page in the browser and waits for its answer on this Mac."""
    verifier, state, got = secrets.token_urlsafe(64), secrets.token_urlsafe(16), {}
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()

    class Answer(BaseHTTPRequestHandler):
        def do_GET(self):
            url = urllib.parse.urlparse(self.path)
            q = {k: v[0] for k, v in urllib.parse.parse_qs(url.query).items()}
            ok = url.path == "/callback" and secrets.compare_digest(q.get("state", ""), state)
            if ok:
                got.update(q)
            self.send_response(200 if ok else 404)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"You can close this page and go back to the reader." if ok else b"Not found.")

        def log_message(self, *a):
            pass        # the address holds the sign-in code

    with HTTPServer(("127.0.0.1", PORT), Answer) as s:
        s.timeout = 1
        webbrowser.open(ACCOUNTS + "/authorize?" + urllib.parse.urlencode({
            "client_id": client, "response_type": "code", "redirect_uri": REDIRECT, "scope": SCOPE, "state": state,
            "code_challenge_method": "S256", "code_challenge": challenge}))
        end = time.monotonic() + wait
        while not got and time.monotonic() < end:
            s.handle_request()
    if "code" not in got:
        raise SpotifyError("Spotify was not connected." if got else "No answer from the sign-in page.")
    with _lock:
        _ask_token(client, "", grant_type="authorization_code", code=got["code"], redirect_uri=REDIRECT, code_verifier=verifier)
