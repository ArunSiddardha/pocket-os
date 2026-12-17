# Communication with the Mac

What has been tested is in [TEST_RESULTS.md](TEST_RESULTS.md).

## What exists today

**Device (V, from CrossPoint code).** A web server on port 80, WebSocket on 81, UDP discovery on 8134 and WebDAV, running only in File Transfer or Calibre mode. I found no login on it. Use it only on a trusted network, and leave it off otherwise.

**Device Bluetooth (V).** NimBLE is present only as a host for page turners and keyboards.

**Mac.** The service reads these:

| Source | Gives | Needed |
|---|---|---|
| `claude agents --json` | Running chats, their status and what they wait for | for Claude |
| `~/.claude/projects` | The text of chats, on a Mac without a Hub | for Claude |
| The Spotify app and its Web API | Music | for Spotify |
| `~/Pocket Files` | Files, scripts and updates | yes |
| A Hub | Calendar, goals, approvals, and starting, stopping and answering any chat | no |
| `fj`, a job manager | Runs AI requests one by one | no |

The Hub is a private service on the author's Mac and not part of this project.

## Transport

Wi-Fi with HTTPS, always started by the device. Bluetooth is deferred: it would need a new Mac service and gives little for text of this size.

```
 X4 Pro                      Mac
+-----------+   HTTPS LAN   +------------------+
| Pocket OS |-------------->| pocketos-bridge  |
| SD cache  |<--------------| own token        |
+-----------+   snapshot    +--------+---------+
                                     | localhost only
                   +-----------+-----+------+-----------+
                   |           |            |           |
                 Claude     Spotify       files     Hub, if any
```

The bridge (`bridge/`) is a small Python FastAPI service on port 8791 of the Mac's LAN address. `pocketctl` controls it.

## Security

1. At home it binds to the Mac's LAN address, never 0.0.0.0, and refuses non-private addresses. Never port-forward it.
2. HTTPS with our own certificate authority. The reader gets `ca.pem` on the SD card and refuses any other certificate.
3. Pairing: a six-digit code, valid for 2 minutes, traded for a random token. The Mac stores only the token's hash.
4. Each token can be revoked. It opens only `/v1/*`.
5. Starting or sending to a Claude chat needs three things: permission on the Mac (`--allow-chat`), the switch on the reader, and a confirm step for each message. A session with full access shows a warning in that step.
6. An opened chat's last 14 messages are sent to the reader and kept in memory only, never on the SD card.
7. Claude approvals cannot be given from the reader, except by sending a chat message.

8. Files come only from the Pocket Files folder. Links that lead out of it are ignored.
9. Music control sends fixed commands to Spotify. Nothing from the reader goes into a script.

The token is plain text on the SD card in `/.pocketos/config.json`. Anyone holding the card can copy it, so run `pocketctl revoke ID` if the reader is lost. Notes, tasks and articles are also stored on the card unencrypted.

## From outside

Off until `pocketctl away on`. Tailscale Funnel then passes raw TCP from port 443 of a public name to 127.0.0.1:8794 on the Mac. The encryption runs from the reader to this service with the same private certificate authority, so Tailscale cannot read it. The reader uses this way only when it is not on the Mac's own network.

The copy of the service behind it is stricter:

- The token is checked before anything else in a request is read.
- No pairing, and no updates or `.bin` files.
- Claude chats can only be read, until `pocketctl away chat-on`.
- After 20 wrong tokens in a minute further wrong ones get 429. Right ones always pass.
- At most 40 connections at a time.

## API, version 1

| Method and path | Purpose |
|---|---|
| POST /v1/pair | Trade a code for a token. The only route without a token |
| GET /v1/snapshot | Everything for Home in one call |
| POST /v1/device/status | Battery, firmware, memory, last error |
| POST /v1/refresh | Drop the Mac's short caches |
| GET /v1/sessions | Claude Code sessions |
| GET /v1/sessions/{id}/messages | Last messages of one chat |
| POST /v1/sessions/{id}/send | Send a message. Returns a job |
| POST /v1/sessions/{id}/stop | Stop a chat the Hub runs. Otherwise 409 |
| GET /v1/workspaces | Projects a new chat can start in. Needs a Hub |
| POST /v1/sessions | Start a chat. Asks for a plan first by default. 202 while the Hub is still starting it: repeat with the same `op_id` |
| GET /v1/files, /v1/files/{id} | List and copy files from Pocket Files |
| GET, POST /v1/media | What is playing, and play, pause, next, previous, louder, quieter |
| /v1/media/queue, /playlists, /jump, /devices, /device | Queue, playlists, play a song from the queue, choose the device |
| GET /v1/prompter, /v1/prompter/{id}, /v1/prompter/{id}/{page} | Scripts, their timing and their drawn pages |
| GET /v1/alerts | What is new since the last time |
| GET /v1/jobs/{id} | State and result of a send, summary or question |
| GET /v1/queue | Mac job queue |
| GET /v1/briefing | Daily briefing |
| GET, POST, PATCH /v1/tasks | Tasks |
| GET, POST, PATCH /v1/notes | Notes, with `?q=` search |
| GET /v1/articles, /v1/articles/{id} | Saved articles |
| POST /v1/articles/{id}/summary | Summary by Claude |
| POST /v1/ask | Question over saved articles |

Request bodies are limited to 32 KB. Every change carries an `op_id`, so a repeat has no second effect.

## Sync behaviour

- Wi-Fi starts with the first request and switches off after 60 seconds without one, so the next tap does not join Wi-Fi again. There is no scheduled sync yet.
- After Home has loaded, chats, tasks, notes, briefing and files are fetched too, behind anything the user asks for.
- The last access point is remembered, so the reader joins it without scanning. The radio runs at full power only during a request.
- The Mac keeps slow answers, such as the calendar, ready. It returns the last one at once and renews it behind.
- Answers are cached on the SD card and shown at once while the fresh copy loads. The age is shown when it is over 5 minutes.
- Task and note changes made offline wait in `/.pocketos/outbox.jsonl` and go first at the next connection. Chat messages are never queued. One that did not arrive is shown as not sent until you open that chat and try again. It is kept in memory only.
- A file is copied under a temporary name and renamed when complete, so a broken copy never looks finished.
- If a note changed on both sides, the reader's version becomes a new note. For a task, the last delivered edit wins.

## Discovery

The last working address first, then a UDP broadcast on port 8792. The certificate decides whether the found Mac is trusted. A DHCP reservation for the Mac is the dependable fix.

## Unknowns

How long waking, connecting and syncing take, and how free memory develops over many syncs, has not been measured on the reader.
