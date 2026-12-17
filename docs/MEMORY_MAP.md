# Memory map

## Factory flash layout (R)

Three sources give the same table: the FreeInk X4 Pro doc, the OTA Unlocker README and muse-pocket's `partitions.xteink-x4-pro.csv`. **Our unit matches it exactly**, read on 2026-12-17.

| Region | Offset | Size | Our rule |
|---|---|---|---|
| Bootloader | 0x0 | up to 0x8000 | never write |
| Partition table | 0x8000 | 0x1000 | never write |
| nvs | 0x9000 | 0x5000 | never bulk write. Holds per-device calibration |
| otadata | 0xE000 | 0x2000 | only through the updater |
| app0 (ota_0) | 0x10000 | 0x7E0000 | updater only |
| app1 (ota_1) | 0x7F0000 | 0x7E0000 | updater only |
| spiffs | 0xFD0000 | 0x14000 | leave alone |
| coredump | 0xFE4000 | 0x1C000 | may be read for crash reports |

The ESP32-S3 standard places the bootloader at 0x0 and the table at 0x8000.

## The main hazard: CrossPoint's table is different (V)

`partitions.csv` in CrossPoint 2.1.0:

| Region | Offset | Size |
|---|---|---|
| app0 | 0x10000 | 0x640000 |
| app1 | **0x650000** | 0x640000 |
| spiffs | 0xC90000 | 0x360000 |
| coredump | 0xFF0000 | 0x10000 |

A normal `pio run -t upload` writes the bootloader, this table and the boot selector along with the app. On a factory X4 Pro that moves app1 and breaks the fallback slot.

CrossPoint has `scripts/app_only_upload.py` to prevent this, but only the Picco environments use it (`platformio.ini:780, 803, 825`). The X4 Pro environments do not.

**Rule: never run `pio run -t upload`, `idf.py flash`, `erase_flash` or `merge_bin` output on this device.** Install only through the SD updater, which reads the live table and writes only the inactive slot.

## Our unit's slots, read 2026-12-17

| Slot | Contents | Size | SHA-256 |
|---|---|---|---|
| app0 | Stock Xteink (`xteink_app` 7.5.4, built 2026-09-05, IDF 6.0.1) | 5,445,680 | 1998cdc3ee8f073d6625194f1cd3c145b3bf683e8621f58d79a1e223c8843b4d |
| app1, booted then | CrossPoint 1.6.5, identical to the official release | 5,632,640 | 9ebd6ef1e0bb39ff8dcbff3947f938cb6158a1bcb1769d3811cb8bc6c6667eab |

Boot selector: sequence 3 and 4, both marked valid. Sequence 4 selects app1. The stock bootloader is 15,600 bytes.

This was before Pocket OS. The first install replaced the stock firmware in app0.

## Which slot boots on other units? (H)

FreeInk's dump booted app1 and held a different app in app0. The Unlocker README says factory units boot app0 with app1 blank. Both may be true for different batches. Ours boots app1 because CrossPoint was installed there.

## Image budget (V)

The official `crosspoint-2.1.0-x4pro.bin`:

| Check | Result |
|---|---|
| SHA-256 | e815cb538285c64ec8c532bcb5b91fd327cfb2f83ae3174f2802fe005199b771, matches GitHub's digest |
| Size | 5,360,960 bytes |
| Chip ID | 9 (ESP32-S3) |
| Appended SHA | valid |
| Board tag | `CROSSPOINT-BOARD-V1:x4pro;` |
| Share of a factory slot | 64.9%, leaving 2,896,576 bytes |
| Share of a CrossPoint-table slot | 81.8% |

Budget: keep Pocket OS under 6,553,600 bytes (0x640000) so it fits either table. That allows about 1.19 MB on top of CrossPoint.

## RAM

- The display buffer is 48,000 bytes (800 x 480 / 8).
- TLS needs at least 40,000 bytes of free heap (`MIN_TLS_FREE_HEAP`).
- Large buffers and JSON documents go in PSRAM. Network, DMA and task stacks need internal RAM.
- On Home our unit reports about 63 KB of free heap and 7.5 MB of free PSRAM.

## Reading the table and otadata (read only)

Only after USB access is confirmed. This does not write flash, but it resets the device into download mode.

```sh
.venv/bin/esptool --chip esp32s3 --port /dev/cu.usbmodemXXXX read-flash 0x8000 0x8000 backups/table-nvs-otadata.bin
```

The output contains NVS, which can include Wi-Fi passwords. `backups/` is ignored by git.
