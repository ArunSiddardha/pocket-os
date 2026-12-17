# Recovery

## Hard rules

- Never write the bootloader, partition table or NVS.
- Never flash another reader's full backup. It carries that reader's calibration.
- Install only with the battery above 50% and a CrossPoint image on the SD card.
- Never interrupt power during an install.

## Make a backup first (read only)

Plug the reader in with a data cable and wake it. `ls /dev/cu.*` should show a new `usbmodem` entry. Then, after the setup in [BUILD.md](BUILD.md):

```sh
mkdir -p backups
.venv/bin/esptool --chip esp32s3 --port /dev/cu.usbmodemXXXX flash-id
.venv/bin/esptool --chip esp32s3 --port /dev/cu.usbmodemXXXX read-flash 0 0x1000000 backups/full-a.bin
.venv/bin/esptool --chip esp32s3 --port /dev/cu.usbmodemXXXX read-flash 0 0x1000000 backups/full-b.bin
shasum -a 256 backups/full-a.bin backups/full-b.bin
```

Expect an ESP32-S3 with 16 MB. This restarts the reader but writes nothing. A difference between the two files inside NVS or otadata can be normal, because the reader saves data between reads. The firmware slots must match.

The backup can contain Wi-Fi passwords. Keep a copy on another disk, and never share or commit it.

If no port appears, try another cable. Some units are reported to have USB locked. **Then no backup is possible**, and the factory firmware may not be restorable.

## The two slots

| | Running | Other slot, the way back |
|---|---|---|
| After the first install | Pocket OS | CrossPoint |
| After the first one-tap update | New Pocket OS | Previous Pocket OS |

Pocket OS:

1. asks before it replaces CrossPoint,
2. checks the whole image before it writes, and again before it switches,
3. counts a new install as good only after its screen has painted and it has run for 3 seconds. Before that, a restart goes back,
4. switches to the other slot after 3 crashes in a row, each soon after a start.

## If something goes wrong

Use the first one that works.

| # | Situation | Action | Tested on a reader |
|---|---|---|---|
| 1 | Pocket OS runs but misbehaves | Settings, then go back to the previous version or CrossPoint | no |
| 2 | It does not start properly | With the reader asleep, hold Right and press Power. The other slot starts | no |
| 3 | A new install hangs | Wait 90 seconds | no |
| 4 | It crashes soon after every start | Leave it alone. After 3 crashes it switches | no |
| 5 | You want CrossPoint back after updates | Settings, Reader settings, SD card firmware update, and choose the CrossPoint file | no |
| 6 | Nothing on the screen, USB works | Write one good app image to one slot with esptool, at an offset read from your own partition table | no |
| 7 | USB does not work | An external flash programmer, with the case open | no |

On stock firmware, hold Power first and add Left and Right for about 5 seconds to flash from the SD card, as users report. Avoid Power with only one side button there: that is reported to open a factory menu with a factory reset.

## Recovery drill

Nobody has finished this drill yet. If you do, please open an issue with what happened.

1. From CrossPoint, install Pocket OS. It starts.
2. Return to CrossPoint from Settings, install again, then return with Right and Power.
3. Install the image from `sh tools/build_pocketos.sh crash1`. It crashes at every start, and the reader must return to CrossPoint by itself. Then try `crash2`, which crashes 10 seconds after every start. After three crashes CrossPoint must start.
4. Offer a cut-off image, one with a changed byte and one for another board. All must be refused before anything is written.
5. Start without the SD card and note what happens.
