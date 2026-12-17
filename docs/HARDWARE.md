# Hardware: Xteink X4 Pro

Audit date: 2026-12-17. Our unit, one X4 Pro, was read over USB afterwards, without writing to it.

## How to read the confidence labels

| Label | Meaning |
|---|---|
| **V** | Verified here, by reading code or checking a file |
| **R** | Reported by a named public source, which may say "confirmed on hardware". Not checked on our unit |
| **H** | Hypothesis or conflicting reports. Must be tested |

No electrical measurement has been made on our unit.

## Read from our unit

From a photo of its About screen, 2026-12-17. These are what CrossPoint reports.

| Item | Value |
|---|---|
| Device | xteink_x4_pro |
| Firmware | CrossPoint 1.6.5 |
| Chip | ESP32-S3 rev 2 |
| Flash | 16 MB |
| Display controller | UC8279 |
| Resolution | 800 x 480 |
| Touch | GT911 |
| Frontlight, clock | Yes, yes |
| Tilt sensor | No |

Read over USB the same day with esptool 5.7.0, without writing:

| Item | Value |
|---|---|
| Chip | ESP32-S3, revision v0.2 |
| PSRAM | 8 MB |
| Flash | 16 MB |
| Secure boot, flash encryption | Both disabled |
| USB | Unlocked |

The exact UC8279 variant ID is not shown. Upstream issue #4825 reports severe ghosting on UC8279 in 2.1.0 with anti-aliasing off, so test for it before settling on 2.1.0.

Main source: FreeInk SDK (commit f588436f), `docs/xteink-x4pro-support.md` and `XTEINK_X4_PRO` at `libs/hardware/BoardConfig/include/BoardConfig.h:1950`. The TuyaOpen, solar_os and draftling pin maps agree with it. TuyaOpen credits FreeInk, so agreement between them is not fully independent proof.

## Model

The X4 and X4 Pro are different machines. The X4 uses an ESP32-C3 and the X4 Pro uses an ESP32-S3. Check yours with `esptool flash-id` before you install anything.

## Core

| Item | Value | Label |
|---|---|---|
| SoC | ESP32-S3, revision v0.2 | V |
| Flash | 16 MB | V |
| PSRAM | 8 MB (V), octal (R) | V, R |
| USB | Native, D- GPIO19, D+ GPIO20. Never drive or probe these | R |
| UART0 | TX 43, RX 44 (solar_os only) | H |
| Peripheral rail | GPIO1 must be HIGH, and held through sleep | R |
| Audio, microphone, motion sensor | None known | H |

## Display

800 x 480 black and white, used in portrait as 480 x 800.

| Signal | GPIO | Label |
|---|---|---|
| SCLK | 12 | R |
| MOSI | 11 | R |
| CS | 13 | R |
| DC | 18 | R |
| RST | 14 | R |
| BUSY (active high) | 6 | R |

**The controller varies by production batch (R).** The SDK probes it at boot with register 0x70 (byte 2) and 0x71:

| ID | Controller |
|---|---|
| 0x01, 0x40 | UC8179 |
| 0x02, 0x03, 0x41, 0x42, 0x67, 0x68, 0x69 | UC8279 |
| anything else | SSD1677 |

BOE panels 0x40 to 0x42 are still marked as awaiting hardware validation upstream. Do not hard-code a controller, and do not trust the NVS value `hw_calib/screenType` alone, because flashing another unit's dump can overwrite it.

SPI clock differs by source: 5 MHz (OEM), 10 (solar_os), 16 (FreeInk), 20 (TuyaOpen). We keep FreeInk's 16.

Refresh behaviour:

- Full, half and fast modes exist in `lib/hal/HalDisplay.h`.
- On UC8179 the SDK's `displayWindow` ignores the rectangle and refreshes the whole panel in partial mode (V, from code). On UC8279 it uses a true window.
- UI code must therefore work when every partial refresh is whole-panel.
- The only timings we have are from an emulator calibrated on one UC8279-0x68 unit: full 1328 ms, fast 483 ms (R). Other panels may differ.
- Open upstream ghosting reports: #4825 (UC8279), #4154 (UC8179).

## Touch

GT911 on I2C: SDA 39, SCL 38, 400 kHz, address 0x5D (alternate 0x14), INT 10, RST 4 (R). Power is GPIO2, active LOW, and also needs GPIO1 HIGH.

The capacitive Home key is bit 0x10 of register 0x814E (R).

Two documentation conflicts:

- One table in the SDK doc lists INT and RST swapped. The text marked confirmed, and the code, use INT 10 and RST 4.
- BoardConfig says `flipY=true` is confirmed by a corner tap. The SDK doc says this is pending, and draftling mirrors X instead for its landscape UI. Label H until our corner-tap test (U5).

## Buttons

| Button | GPIO | Notes | Label |
|---|---|---|---|
| Left | 0 | Boot strap pin. Holding it at reset can enter download mode | R |
| Right | 7 | Used for CrossPoint recovery | R |
| Power | 3 | Only wake source from deep sleep | R |

All are active low.

## Storage

microSD over native SDMMC, 1-bit, 40 MHz: CLK 41, CMD 42, D0 40 (R). SPI mode gets no response.

Power is GPIO5, active LOW. Before every mount: HIGH for 80 ms, LOW for 120 ms, then stay LOW.

## Power, battery, clock, light

| Part | Detail | Label |
|---|---|---|
| Fuel gauge | CW2017 at 0x63, needs an 80-byte battery profile, charge at register 0x04 | R |
| Charger status | GPIO21, active high | R |
| USB power detect | Pin not identified | unknown |
| Clock | BM8563/PCF8563 compatible, 0x51 | R |
| Frontlight | Cool GPIO8, warm GPIO9, active high. 25 kHz or 10 kHz PWM depending on source | R |
| Battery capacity and sleep current | No trustworthy source found | unknown |

## Unknowns and how to verify them

Steps marked "no flash" change nothing on the device.

| ID | Question | How to verify | Flash? |
|---|---|---|---|
| U1 | Answered: stock Xteink 7.5.4 is intact in app0 | Done | no flash |
| U2 | Answered: USB is unlocked | Done | no flash |
| U3 | Controller is UC8279 (answered). Which variant ID? | Serial boot log or a test build | no flash if the log shows it |
| U4 | Answered: factory table, boots app1 | Done, see MEMORY_MAP.md | no flash |
| U5 | Touch orientation | Tap all four corners in a test screen and log coordinates | needs our build |
| U6 | Refresh times and ghosting on our panel | Log BUSY time for 20 full and 20 fast refreshes, photograph the result | needs our build |
| U7 | Sleep current | USB power meter cannot see it. Use an inline meter (Nordic PPK2 or similar) on the battery lead, or log battery percent across 72 hours asleep | no flash for the 72 hour test |
| U8 | Does timer wake work with the rails held? | Wake every 5 minutes for 2 hours, count wakes, confirm touch and SD work after each | needs our build |
| U9 | USB power detect pin | Log charger status with the cable in and out. Do not scan unknown pins | needs our build |

## Sources

| Source | Commit | Used for |
|---|---|---|
| crosspoint-reader 2.1.0 | 67cd59b8 | Firmware base |
| freeink-sdk | f588436f | Pins, drivers, hardware notes |
| crosspoint-tools | 5ce4850 | Stock update format, partition table |
| muse-pocket | 5e894e3 | Recovery pattern, partition table |
| CrossNext | 395b54d | App and launcher patterns |
| eink-qemu | 7697d47 | Display timings |
| solar_os, draftling, TuyaOpen | fa9bc0b, 21650ba, fc514df | Pin cross-checks |
