"""Spotify on this Mac, or on another device the user chose. Play opens it here when it is closed.

macOS asks once whether the bridge may control Spotify. Until that is allowed, nothing here works."""
import hashlib
import io
import re
import subprocess
import threading
import time

import httpx
from PIL import Image, ImageOps

from . import config, spotify
from .textfmt import plain

ACTIONS = {"playpause": "playpause", "next": "next track", "previous": "previous track"}
COVER = 256        # pixels a side, a multiple of 8
_lock = threading.Lock()
_cover_lock = threading.Lock()
_covers: dict = {}      # id: [address, picture or None]


class MediaError(Exception):
    pass


def _osa(script: str, timeout: float = 6) -> str:
    try:
        r = subprocess.run([config.OSASCRIPT, "-e", script], capture_output=True, text=True, timeout=timeout,
                           stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise MediaError("The Mac did not answer. It may be asking for permission on its screen.") from e
    if r.returncode:
        if "-1743" in r.stderr or "Not authorized" in r.stderr:
            raise MediaError("Allow this on the Mac first: System Settings, Privacy & Security, Automation.")
        raise MediaError("Spotify could not do this.")
    return r.stdout.strip()


def _installed() -> bool:
    return any(p.exists() for p in config.SPOTIFY)


def _running() -> bool:
    # The process list, not AppleScript: AppleScript stalls when asked about an app that is not installed.
    try:
        return subprocess.run(["/usr/bin/pgrep", "-x", "Spotify"], capture_output=True, timeout=3,
                              stdin=subprocess.DEVNULL).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def _open() -> None:
    subprocess.run(["/usr/bin/open", "-g", "-a", "Spotify"], capture_output=True, timeout=5, stdin=subprocess.DEVNULL)
    for _ in range(20):
        if _running():
            time.sleep(1)       # it answers a moment after it appears
            return
        time.sleep(0.2)
    raise MediaError("Spotify is still opening. Press play again.")


def _fetch(url: str) -> bytes:
    # The 300 pixel cover arrives faster than the 640 one, and the reader shows 256.
    for address in dict.fromkeys((url.replace("ab67616d0000b273", "ab67616d00001e02"), url)):
        r = httpx.get(address, timeout=6)
        if r.status_code == 200 and len(r.content) < 3_000_000:
            return r.content
    raise ValueError("no cover")


def _pixels(data: bytes) -> bytes:
    """One bit a pixel, rows from the top, the first pixel in the highest bit, 1 for black."""
    img = ImageOps.fit(Image.open(io.BytesIO(data)).convert("L"), (COVER, COVER))
    return bytes(b ^ 255 for b in ImageOps.autocontrast(img, cutoff=1).convert("1").tobytes())


def cover(cid: str) -> bytes | None:
    """The picture for an id from now(), or None."""
    with _cover_lock:       # a second caller waits for the first one's download
        got = _covers.get(cid)
        if got and got[1] is None:
            try:
                got[1] = _pixels(_fetch(got[0]))
            except Exception:
                return None     # the song plays on without its cover
        return got and got[1]


def _cover_id(url: str) -> str:
    """Names the cover and starts loading it. Only Spotify's own picture server is ever asked."""
    if not re.fullmatch(r"https?://i\.scdn\.co/image/[0-9a-f]+", url):
        return ""
    url = "https" + url[url.index(":"):]
    cid = hashlib.sha256(url.encode()).hexdigest()[:16]
    if cid not in _covers:
        while len(_covers) >= 20:
            _covers.pop(next(iter(_covers)), None)
        _covers[cid] = [url, None]
        threading.Thread(target=cover, args=(cid,), daemon=True, name="cover").start()
    return cid


# One script does the press and reports the result, because starting a script takes longer than everything in it.
# It looks again for up to a second, since Spotify needs a moment to report a new song.
READ = """tell application "Spotify"
set was to ""
try
set was to (id of current track) & (player state as text)
end try
%s
set s to player state as text
set v to sound volume
set t to ""
set r to ""
set u to ""
try
set t to name of current track
set r to artist of current track
set u to artwork url of current track
end try
return s & linefeed & v & linefeed & t & linefeed & r & linefeed & u
end tell"""
WAIT = """
repeat 25 times
try
if (id of current track) & (player state as text) is not was then exit repeat
end try
delay 0.04
end repeat"""
LEVEL = """set n to sound volume %s 10
if n > 100 then set n to 100
if n < 0 then set n to 0
set sound volume to n"""
# Skips one song at a time until the wanted one plays, so the rest of the queue keeps its order. When it does not come
# up, it is played directly.
JUMP = """set wanted to "%s"
%srepeat %d times
try
if (id of current track) is wanted then exit repeat
set here to id of current track
on error
exit repeat
end try
next track
repeat 50 times
try
if (id of current track) is not here then exit repeat
end try
delay 0.02
end repeat
try
if (id of current track) is wanted or (id of current track) is here then exit repeat
end try
end repeat
set there to ""
try
set there to id of current track
end try
if there is not wanted then
play track wanted
else if player state is not playing then
play
end if"""
# Far down the queue, skipping takes too long. The song is started inside the playlist or album that is playing.
WITHIN = """try
play track wanted in context "%s"
repeat 50 times
if (id of current track) is wanted then exit repeat
delay 0.02
end repeat
end try
"""
NEAR = 4
PRESS = {**{k: v + WAIT for k, v in ACTIONS.items()}, "louder": LEVEL % "+", "quieter": LEVEL % "-"}
EMPTY = {"app": "", "playing": False, "title": "", "artist": "", "volume": -1, "cover": "", "error": "", "device": "", "other": False}
MAC = "mac"
LOOK = 8        # seconds between looks at which device plays
AGREE = 6       # seconds a choice stands before a look may overrule it, since Spotify reports it late
_far: dict | None = None        # the other device in use: id and name. None is this Mac
_far_state: dict = {}           # what it last reported
_far_seen = 0.0
_chosen = 0.0
_looked = 0.0
_mac_name = ""


def mac_name() -> str:
    global _mac_name
    if not _mac_name:
        try:
            r = subprocess.run(["/usr/sbin/scutil", "--get", "ComputerName"], capture_output=True, text=True, timeout=3,
                               stdin=subprocess.DEVNULL)
            _mac_name = r.stdout.strip() or "This Mac"
        except (OSError, subprocess.TimeoutExpired):
            return "This Mac"
    return _mac_name


def _is_mac(d: dict) -> bool:
    return d.get("type") == "Computer" and d.get("name") == mac_name()


def _label(name: str) -> str:
    return " ".join(plain(name).split())[:40] or "Device"


def _state(press: str = "", timeout: float = 6) -> dict:
    got = _osa(READ % press, timeout).split("\n") + [""] * 5
    return {**EMPTY, "app": "Spotify", "playing": got[0] == "playing", "volume": int(got[1]) if got[1].isdigit() else -1,
            "title": got[2][:200], "artist": got[3][:200], "cover": _cover_id(got[4]), "device": _label(mac_name())}


def _far_from(p: dict) -> dict:
    """The reader's view of Spotify's own report about the other device."""
    d, t = p.get("device") or {}, p.get("item") or {}
    by = ", ".join(a.get("name") or "" for a in t.get("artists") or []) or (t.get("show") or {}).get("name") or ""
    art = (t.get("album") or t).get("images") or []
    art = min((i for i in art if i.get("url")), key=lambda i: abs((i.get("width") or 640) - 300), default={})
    level = d.get("volume_percent") if d.get("supports_volume", True) else None
    return {**EMPTY, "app": "Spotify", "playing": bool(p.get("is_playing")), "title": (t.get("name") or "")[:200],
            "artist": by[:200], "volume": -1 if level is None else level, "cover": _cover_id(art.get("url") or ""),
            "device": _label(d.get("name") or (_far or {}).get("name") or ""), "other": True, "song": t.get("uri") or ""}


def _follow(p: dict) -> None:
    """Goes where the music is, for example after it was moved on the phone."""
    global _far, _far_state, _far_seen
    d = p.get("device") or {}
    if d.get("id") and d["id"] != (_far or {}).get("id") and (p.get("is_playing") or _far is None):
        if _is_mac(d):
            _far = None
        elif p.get("is_playing"):
            _far = {"id": d["id"], "name": d.get("name") or ""}
    if _far and d.get("id") == _far["id"]:
        _far_state, _far_seen = _far_from(p), time.monotonic()


def _look() -> None:
    """Checks now and then, behind the answer, whether another device has the music."""
    global _looked
    if time.monotonic() - _looked < LOOK or not spotify.can_control():
        return
    _looked = asked = time.monotonic()

    def run():
        try:
            p = spotify.player()
        except Exception:
            return
        with _lock:
            if asked - _chosen > AGREE:
                _follow(p)
    threading.Thread(target=run, daemon=True, name="look").start()


def _far_now() -> dict:
    """What the other device plays. The caller holds the lock."""
    global _far_state, _far_seen
    p = spotify.player()
    if time.monotonic() - _chosen > AGREE:
        _follow(p)
        if _far is None:
            return _near()
    if (p.get("device") or {}).get("id") == _far["id"]:
        _far_state, _far_seen = _far_from(p), time.monotonic()
        return _far_state
    return {**EMPTY, "app": "Spotify", "device": _label(_far["name"]), "other": True}      # chosen, and nothing plays there yet


def _far_tell(*a, **k) -> None:
    global _far
    try:
        spotify.tell(*a, **k)
    except spotify.Gone:
        _far = None
        raise


def _far_press(action: str) -> dict | None:
    global _far_state, _far_seen
    s = _far_state if time.monotonic() - _far_seen < 6 else _far_now()
    if _far is None:        # the music moved to this Mac meanwhile
        return None
    to = _far["id"]
    if action in ("louder", "quieter"):
        if s["volume"] < 0:
            raise MediaError("That device keeps its own volume.")
        level = min(100, max(0, s["volume"] + (10 if action == "louder" else -10)))
        _far_tell("PUT", "/volume", to, volume_percent=level)
        s = {**s, "volume": level}
    elif action == "playpause":
        _far_tell("PUT", "/pause" if s["playing"] else "/play", to)
        s = {**s, "playing": not s["playing"]}
    else:
        _far_tell("POST", "/" + action, to)
        return _far_after(lambda n: n.get("song") != s.get("song"))
    _far_state, _far_seen = s, time.monotonic()     # Spotify itself reports this a moment later
    return s


def _far_after(done) -> dict:
    for _ in range(4):
        time.sleep(0.25)
        s = _far_now()
        if done(s):
            break
    return s


def _near() -> dict:
    if not _running():
        return {**EMPTY, "device": _label(mac_name()), "error": "Press play to open Spotify on the Mac." if _installed() else
                "Spotify is not installed on the Mac."}
    try:
        return _state()
    except MediaError as e:
        return {**EMPTY, "app": "Spotify", "device": _label(mac_name()), "error": str(e)}


def devices() -> list:
    """This Mac first, then every other device Spotify can reach now."""
    here = [{"id": MAC, "name": _label(mac_name()), "kind": "This Mac", "on": _far is None}]
    return here + [{"id": d["id"], "name": _label(d.get("name") or ""), "kind": {"Smartphone": "Phone"}.get(d.get("type"), str(d.get("type") or "")[:20]),
                    "on": _far is not None and d["id"] == _far["id"]}
                   for d in spotify.devices() if not _is_mac(d)]


def choose(device: str) -> dict:
    """Moves the music to a device. It goes on playing there if it was playing."""
    global _far, _chosen, _far_state, _far_seen
    with _lock:
        if device == MAC:
            if _far is None:
                return _near()
            if not _installed():
                raise MediaError("Spotify is not installed on the Mac.")
            if not _running():
                _open()
            for _ in range(8):      # a moment passes before Spotify knows that this Mac is there
                mac = next((d for d in spotify.devices() if _is_mac(d)), None)
                if mac:
                    break
                time.sleep(0.5)
            else:
                raise MediaError("Spotify on the Mac is not ready yet. Try again.")
            spotify.tell("PUT", "", body={"device_ids": [mac["id"]]})
            _far, _chosen = None, time.monotonic()
            time.sleep(0.5)
            return _near()
        d = next((d for d in spotify.devices() if d["id"] == device), None)
        if not d:
            raise MediaError("That device is no longer available. Choose another.")
        spotify.tell("PUT", "", body={"device_ids": [device]})
        _far, _chosen = {"id": device, "name": d.get("name") or ""}, time.monotonic()
        _far_state, _far_seen = {}, 0.0
        return _far_after(lambda s: s["title"])


def now() -> dict:
    with _lock:
        if _far:
            try:
                return _far_now()
            except spotify.SpotifyError as e:
                return {**EMPTY, "app": "Spotify", "device": _label((_far or {}).get("name") or ""), "other": True, "error": str(e)}
        _look()
        return _near()


def play(playlist: str, song: str = "") -> dict:
    """Plays a playlist, from `song` on when given. The caller has checked both against their patterns."""
    where = f"spotify:playlist:{playlist}"
    with _lock:
        if _far:
            was = _far_state.get("song")
            _far_tell("PUT", "/play", _far["id"], {"context_uri": where, **({"offset": {"uri": song}} if song else {})})
            return _far_after(lambda s: s["playing"] and (s.get("song") == song if song else s.get("song") != was))
        if not _running():
            if not _installed():
                raise MediaError("Spotify is not installed on the Mac.")
            _open()
        return _state((f'play track "{song}" in context "{where}"' if song else f'play track "{where}"') + WAIT)


def jump(song: str, place: int) -> dict:
    """Plays a song from the queue. `place` is how many songs come before it."""
    within = ""
    if place > NEAR:
        try:
            got = (spotify.player().get("context") or {}).get("uri") or ""
            within = got if re.fullmatch(r"spotify:(playlist|album|artist|show):[A-Za-z0-9]{22}", got) else ""
        except spotify.SpotifyError:
            pass
    with _lock:
        if _far and within:
            try:
                _far_tell("PUT", "/play", _far["id"], {"context_uri": within, "offset": {"uri": song}})
                s = _far_after(lambda s: s.get("song") == song)
                if s.get("song") == song:
                    return s
            except spotify.Gone:
                raise
            except spotify.SpotifyError:
                pass        # not part of what plays, so it is skipped to
        if _far:
            to = _far["id"]
            for _ in range(place + 1):
                _far_tell("POST", "/next", to)
            s = _far_after(lambda s: s.get("song") == song)
            if s.get("song") != song:
                _far_tell("PUT", "/play", to, {"uris": [song]})
                s = _far_after(lambda s: s.get("song") == song)
            return s
        if not _running():
            raise MediaError("Press play to open Spotify on the Mac.")
        # A song from outside the playlist would not come up by skipping either once the place has changed.
        return _state(JUMP % (song, WITHIN % within if within else "", 0 if within else place + 1), 10)


def act(action: str) -> dict:
    """Does one press and returns what plays after it."""
    with _lock:
        got = _far_press(action) if _far else None
        if got:
            return got
        if _running():
            return _state(PRESS[action])
        if not _installed():
            raise MediaError("Spotify is not installed on the Mac.")
        if action != "playpause":
            raise MediaError("Press play to open Spotify on the Mac.")
        _open()
        return _state("play" + WAIT)
