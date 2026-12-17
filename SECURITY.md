# Security

Please report a security problem privately, through "Report a vulnerability" on this repository's Security tab, not in a public issue.

## Keep your Mac off the public internet

- **At home you need nothing extra.** The service answers on your local network only, and only to readers you paired.
- **Never open a port on your router for it**, and never put it behind a public proxy or tunnel of your own.
- **For your phone, laptop and other computers, use Tailscale's private network.** Only devices signed in to your own tailnet can reach it. Do not use Funnel for them.
- **The reader is the exception.** It cannot run Tailscale, so using it away from home needs Tailscale Funnel, and Funnel is public: anyone on the internet can reach the door. It is locked. The connection is encrypted up to your Mac, every request needs the reader's key, and pairing and updates are refused from outside. A locked public door is still more exposed than none.
- So `pocketctl away` is off until you switch it on. Switch it on for a trip and off afterwards with `pocketctl away off`. Leave `chat-off` as it is unless you need to send messages to Claude from outside.
- On shared Wi-Fi, such as in a café, stop the service or leave the Mac's firewall on. Others on that network could reach the door there too.

## What to know before you use it

- The token that opens your Mac's service is plain text on the reader's SD card. If you lose the reader, run `pocketctl revoke ID`.
- Notes, tasks and saved answers on the card are not encrypted.
- `bridge/data` holds the private keys, the Spotify sign-in and the list of readers. Never share or commit it.
- Files in `bridge/data/integrations` run with your rights. Never add one you have not read.
- A flash backup of your reader contains your Wi-Fi passwords.
- A reader paired with `--allow-chat` can send messages to Claude Code on your Mac. Claude then acts with whatever permissions that chat has.
- CrossPoint's File Transfer screen has no login. Use it only on a network you trust.

How the connection is protected is described in [docs/COMMUNICATION.md](docs/COMMUNICATION.md).
