# Install

Commands are run from the project folder. Read [RECOVERY.md](RECOVERY.md) before step 5.

## What the install changes

The reader has two firmware slots. CrossPoint's updater writes the slot that is not running, so Pocket OS takes that one and CrossPoint stays in the other as the way back. The bootloader, partition table and calibration are not written.

## On the Mac

1. Prepare and start the service:

   ```sh
   sh bridge/setup.sh
   bridge/pocketctl install-service
   ```

   It runs at once and after every login. macOS may ask whether Python may accept incoming connections. Allow it.
2. Build the firmware, as described in [BUILD.md](BUILD.md). The result is `build-output/pocketos/Pocket OS x.y.z.bin`.

## On the SD card

3. Charge the reader above 50% and back up the card.
4. Put these on the card:
   - `Pocket OS x.y.z.bin`
   - the official CrossPoint image for the X4 Pro, for recovery
   - the `.pocketos` folder, written by `bridge/pocketctl card /Volumes/NAME`

## On the reader

5. In CrossPoint, open Settings, System, SD Card Firmware Update. Choose the Pocket OS file and confirm. Do not press Power until it restarts.
6. Wait for the Pocket OS home screen, then about 10 seconds more. Until then a restart goes back to CrossPoint, on purpose.
7. Open Settings and join your home Wi-Fi. Networks saved in CrossPoint carry over.
8. On the Mac run `bridge/pocketctl pair`. Add `--allow-chat` if this reader may send messages to Claude.
9. On the reader open Settings, pair, and type the code within 2 minutes.

## Updates

Build a new version, then run `bridge/pocketctl send "build-output/pocketos/Pocket OS x.y.z.bin"`. Home shows Update within about 2 minutes. An update needs home Wi-Fi and 30% battery.

**The first update from inside Pocket OS replaces CrossPoint**, and the reader asks before it does. From then on the previous Pocket OS is the way back. Keep the CrossPoint file on the card, so you can install it again from Reader settings.

Older `Pocket OS x.y.z.bin` files are removed from the reader's card by themselves. Books and the CrossPoint file are not touched.

## Spotify

Play, pause, skip and volume need only the Spotify app. The first time, macOS asks on the Mac's screen whether the service may control Spotify.

For the queue, playlists and other devices:

1. Create an app at https://developer.spotify.com/dashboard with the Web API.
2. Add the redirect address `http://127.0.0.1:8793/callback`.
3. Run `bridge/pocketctl spotify CLIENT_ID` and approve it in the browser. The client secret is not needed, so do not enter it anywhere.

## Away from home

**Skip this if you use the reader only at home.** It is the one step that makes your Mac reachable from the public internet. For other devices, use Tailscale's private network instead. The reader cannot join that, so it needs Funnel, which is public but locked. Read [SECURITY.md](../SECURITY.md) first, and run `bridge/pocketctl away off` when you are back.

This needs [Tailscale](https://tailscale.com) on the Mac with Funnel allowed. The reader needs nothing extra.

```sh
bridge/pocketctl away on
```

Connect the reader at home once afterwards, so that it learns the address. From outside it cannot pair or update, and can only read Claude chats until you run `bridge/pocketctl away chat-on`. How it is protected: [COMMUNICATION.md](COMMUNICATION.md).

## Files and scripts

Put files in the `Pocket Files` folder in your home folder, or run `bridge/pocketctl send FILE`. EPUB, text, Markdown, XTC and BMP files are copied as they are. Word, RTF, ODT and HTML files become plain text. Text, Markdown and Word files are also teleprompter scripts.

## Commands

| Command | Effect |
|---|---|
| `pocketctl devices` | Lists readers, last contact and IDs |
| `pocketctl chat on ID`, `off ID` | Whether a reader may send messages to Claude |
| `pocketctl revoke ID` | Blocks a lost reader at once |
| `pocketctl away on`, `off`, `status` | Access from outside |
| `pocketctl send FILE...` | Puts files in Pocket Files |
| `pocketctl check` | Shows what Home would receive |

To stop the service: `launchctl bootout gui/$(id -u)/com.feynix.pocketos.bridge`.

## Optional settings

`bridge/data/settings.json` can hold `claude` (path of the command), `library` (a folder of Markdown articles), `fj` (a job manager) and `hub_url` with `hub_token_file` (a Hub). All are optional.
