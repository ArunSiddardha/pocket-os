# Pocket OS

Firmware that turns an Xteink X4 Pro e-reader into a small terminal for your Mac. You can still read books on it. It is built on [CrossPoint](https://github.com/crosspoint-reader/crosspoint-reader).

![Home, Claude chats, teleprompter settings and a running script](docs/images/screens.png)

*Pictures from the simulator, with invented data.*

## What it does

- **Claude:** read your Claude Code chats and see which one is waiting for you.
- **Spotify:** play, pause, skip, pick a song from the queue or a playlist, see the cover and choose the device that plays.
- **Teleprompter:** a script page by page, line by line or a few words at a time. A tap turns the page, or it moves on by itself at a speed you set. It can be mirrored for glass.
- **Files:** put a file in a folder on the Mac, then tap it on the reader to copy it.
- **Tasks and notes:** they also work offline and sync at the next connection.
- **Alerts:** a new file, a finished chat or a new version, while the reader is awake.
- **Updates:** tap Update on Home.
- **Away from home:** an encrypted connection to your Mac, off until you switch it on. Read the warning below first.

## Is it safe to install?

This is an early version, used on one reader so far. Read this first:

- It is only for the **Xteink X4 Pro** (ESP32-S3). The plain X4 has a different chip and cannot run it.
- It replaces firmware on your device, and that can go wrong. Make the backup in [docs/RECOVERY.md](docs/RECOVERY.md) before you start.
- **Never run `pio run -t upload`.** CrossPoint's partition table differs from the factory one, and an upload would write it. The build blocks this.
- What has been tested, and what has not, is in [docs/TEST_RESULTS.md](docs/TEST_RESULTS.md).

## Keep your Mac private

Your reader talks only to your own Mac. There is no account, no shared server and no tracking, and each copy makes its own keys.

> [!WARNING]
> **Do not put this service on the public internet.** Never open a router port for it. To reach your Mac from a phone or laptop, use [Tailscale's](https://tailscale.com) private network, where only your own devices get in.
>
> The reader cannot run Tailscale. Using it away from home therefore needs Tailscale **Funnel**, which is public: anyone can reach the door, and only your paired reader has the key. It is off by default. If you use it only at home, leave it off.

What protects you, and what does not, is in [SECURITY.md](SECURITY.md). If the reader is lost, run `bridge/pocketctl revoke ID` at once.

## How it fits together

```
 Reader  ---- your Wi-Fi, encrypted ---->  small service on your Mac
 (Pocket OS)                                 |- Claude Code chats
                                             |- Spotify
                                             |- the Pocket Files folder
                                             |- tasks and notes
                                             '- your own integrations
```

The Mac does the work. The reader shows the result, keeps a copy on its card, and sleeps.

## What you need

- An Xteink X4 Pro with CrossPoint already installed, and a microSD card
- A Mac that stays on, with Python 3.11 or newer
- Claude Code, for the Claude screens
- The Spotify app, for music. The queue, playlists and other devices need Spotify Premium and a free Spotify developer app

## Start

```sh
git clone --recurse-submodules https://github.com/ArunSiddardha/pocket-os.git
cd pocket-os
sh bridge/setup.sh
bridge/pocketctl serve
```

Then follow [docs/INSTALL.md](docs/INSTALL.md) to build the firmware, install it and connect the reader. To try it without a reader, build the simulator: [docs/BUILD.md](docs/BUILD.md).

## Make it yours

You can connect your own calendar, weather or anything else with a small Python file on the Mac, and no firmware change. You can also add screens, leave out apps and build your own version. See [docs/MAKE_IT_YOURS.md](docs/MAKE_IT_YOURS.md).

## What works only with a Hub

On the author's Mac, a private service called the Hub adds a calendar, goals and more control over chats. It is not part of this project. Without it:

- You can read every recent chat, but reply only to chats that run in the background on the Mac.
- New chats are started, and running ones stopped, on the Mac.
- Home and Briefing show tasks and chats. A calendar needs an integration.

Starting and answering any chat without the Hub is the most useful thing to add next. `bridge/pocketos_bridge/sources.py` is the place.

## Documents

- [Install](docs/INSTALL.md) and [recovery](docs/RECOVERY.md)
- [Make it yours](docs/MAKE_IT_YOURS.md)
- [Build and test](docs/BUILD.md)
- [How it is put together](docs/FIRMWARE_ARCHITECTURE.md)
- [The connection to the Mac](docs/COMMUNICATION.md)
- [The hardware](docs/HARDWARE.md) and its [memory map](docs/MEMORY_MAP.md)
- [Test results](docs/TEST_RESULTS.md)
- [Security](SECURITY.md)

## Help and changes

Questions and bug reports go in this repository's Issues. Say which version you run, shown by `bridge/pocketctl devices`, and whether it happens in the simulator too. Never post tokens, keys, backups or the contents of `bridge/data`. Report security problems privately, as described in [SECURITY.md](SECURITY.md).

Pull requests are welcome. Tests on other X4 Pro units and a finished recovery drill would help most.

## Licence

[MIT](LICENSE). Pocket OS stands on other people's work, listed in [NOTICE.md](NOTICE.md), above all CrossPoint and the FreeInk SDK. Compiled images include GPL code, also explained there.
