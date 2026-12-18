# Test results

As of 18 December 2026, version 0.1.12. One reader has been used: an X4 Pro with a UC8279 display controller.

## Seen on the reader

- Install from CrossPoint 1.6.5
- One-tap updates, several versions in a row up to 0.1.7
- Pairing, Home and status reports to the Mac
- Spotify: requests to skip, and to play a song from the queue or a playlist, reached the Mac

## Tested on the Mac or in the simulator only

The simulator is the same app code compiled for the Mac, with stand-ins for the screen, touch and Wi-Fi.

- Versions 0.1.8 to 0.1.12: the teleprompter's line by line and few-words modes, moving on with a tap, and the bar that shows the page's time
- Choosing the Spotify device
- Access from outside. The server side was checked over its public address, and the reader's TLS library, built for the Mac, accepts its certificate and refuses wrong ones
- Reading chats without a Hub
- Offline changes to tasks and notes, conflicts between two versions of a note, and copies that break off
- The image check refuses flipped and cut-off files

58 automated tests cover the Mac service: pairing, tokens, revoking, repeated requests, files, music, the teleprompter, access from outside, integrations, and Macs without a Hub.

## Not tested

- The recovery drill in [RECOVERY.md](RECOVERY.md)
- Battery life, asleep or in use
- Screen speed and traces of old text on a few fast pages in a row
- The other display controllers the X4 Pro can have
- Any reader other than the one above
- Large books in Pocket OS
