# Make it yours

Everyone runs their own copy: your reader talks only to your Mac, with keys made on your Mac. There is no shared server and no account. Start with [BUILD.md](BUILD.md) and the simulator, so you can see a change before it goes on a reader.

## Connect your own service

This needs no firmware change. Put a Python file in `bridge/data/integrations/`. Git ignores that folder, so passwords and addresses in it stay with you. Try the example first:

```sh
mkdir -p bridge/data/integrations
cp bridge/examples/countdown.py bridge/data/integrations/
```

Open Briefing on the reader and tap Update. A file can define two functions, and needs only one:

```python
def events():
    """Shown on Home as the next event, and in Briefing under Today."""
    return [{"title": "Dentist", "start": "2027-01-12T09:30:00+01:00", "end": "2027-01-12T10:00:00+01:00"}]

def briefing():
    """A section in Briefing: a heading and up to 12 lines."""
    return "Weather", ["Rain until noon", "4 degrees"]
```

- Answers are used again for 5 minutes, so a slow service is not asked each time. The first request waits for it, so give network calls a timeout of a few seconds.
- A file that fails is left out, and the reason goes to the service's log.
- The file runs on your Mac with your rights. Use only files you have read.
- Changes to a file are picked up by themselves. New Python packages go in with `bridge/.venv/bin/python -m pip install NAME`.

## Leave out apps

Add a line to `build_flags` under `[env:pocketos-x4pro]` in `firmware/platformio.pocketos.ini`, and the same under `[env:pocketos-sim]`:

```ini
  -DPOCKETOS_WITHOUT_MUSIC
```

The names are `CHATS`, `BRIEFING`, `TASKS`, `NOTES`, `ARTICLES`, `FILES`, `MUSIC`, `PROMPTER` and `JOBS`. Articles and Jobs are left out already. Remove their line to get them back. Jobs also needs a job manager on the Mac.

## Add a screen

1. Add a route that returns JSON in `bridge/pocketos_bridge/app.py`. Give it `d=Depends(device)`, or it would be open to everyone on your network.
2. Copy a small app in `firmware/src/pocketos/apps/`. `Briefing.cpp` shows text, and `ScriptList` in `Prompter.cpp` shows a list.
3. Declare its factory in `Apps.h`.
4. Add it to `Item` and `ENTRIES` in `Home.cpp`, with an icon in `ui/IconData.h`: 48 x 48, one bit per pixel. Check Home in the simulator, because space is limited.

The screen is slow to change and has no grey here. Show the saved copy first, then the answer, and draw again only when something changed.

## Release your own version

1. Raise `VERSION` in `firmware/src/pocketos/core/Config.h`. The reader offers only a higher number. Keep the form `Pocket OS x.y.z`, because updates and the clean-up of old files depend on it.
2. Keep both image tags, `CROSSPOINT-BOARD-V1:x4pro;` and the one in `core/ImageCheck.h`. They stop an image from going on the wrong device.
3. Build, then `bridge/pocketctl send` the file. Your readers see Update on Home.

Two things not to change unless you know exactly why: the boot guard in `core/BootGuard.cpp`, which is the way back after a bad build, and `scripts/pocketos_guard.py`, which blocks unsafe uploads.

## Other devices

Only the X4 Pro is supported. CrossPoint runs on more readers, but the screens, the image check and the update slots here were written for this one.

## Before you share your copy

Never publish `bridge/data`, `backups` or an image of your SD card. They hold keys, sign-ins and Wi-Fi passwords. Git ignores the first two. The licence is MIT: keep the notices in `LICENSE` and [NOTICE.md](../NOTICE.md), which also explains what applies to compiled images.
