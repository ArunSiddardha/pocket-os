# Firmware architecture

## Base decision

Fork CrossPoint at tag 2.1.0 (commit 67cd59b8, MIT, FreeInk SDK f588436f). It already drives this board's display, touch, light, SD, clock and battery, and keeps the e-reader.

It must be a downstream fork: upstream's `SCOPE.md` excludes apps, notes and active connectivity.

| Project | Use | Reason |
|---|---|---|
| CrossPoint 2.1.0 | Base | Best X4 Pro support, official releases |
| CrossNext 2.1.0, CrossPlay | Borrow patterns, with attribution | App launcher, tasks and notes apps, desktop simulator. CrossNext is based on the older CrossPoint 2.0.0 |
| muse-pocket (Apache-2.0) | Borrow the recovery pattern | Keeps CrossPoint in the other slot |
| eink-qemu | Possible emulator | Models one UC8279 X4 Pro only |
| solar_os, draftling, TuyaOpen | Pin cross-checks | Separate frameworks |
| papyrix, paperpaw, tesserae, touch-licorice-apps | Not used now | Different base or stock firmware dependency |

## What CrossPoint gives us (V, from code)

```
+-----------------------------------------------+
| Activities: reader, library, settings, files  |
+-----------------------------------------------+
| ActivityManager: stack, one render task, lock |
+-----------------------------------------------+
| FreeInkUI: lists, tabs, touch targets         |
+-----------------------------------------------+
| lib/hal: display, input, power, storage       |
+-----------------------------------------------+
| freeink-sdk: BoardConfig and drivers          |
+-----------------------------------------------+
| Arduino core 3.3.11 on ESP-IDF 5.5            |
+-----------------------------------------------+
```

- Build: `x4pro-gh_release` (`platformio.ini:607`), pioarduino 55.03.311. It extends `base`, not `firmware_tuned`, so USB storage keeps working.
- New screens use `UiListActivity`, `UiTabListActivity` or `UiAppHost`. Back, Home and menu gestures are handled globally. We never write raw touch maths.
- State lives on the SD card under `/.crosspoint/`.

## Sleep and wake (V, from code)

- Deep sleep wakes by the power button only, through ext1 (`PowerManager.cpp:50`).
- The only timer wake in the HAL is inside `#if FREEINK_DEVICE_PICCO` (`HalPowerManager.cpp:167-188`), and it is light sleep. The X4 Pro has none.
- Touch cannot wake the device because its power is cut in sleep.
- Auto sleep defaults to 10 minutes. Active Wi-Fi blocks low-power mode.

So an unattended morning briefing needs new timer-wake code. Until then, content syncs when you wake the device.

## OTA and rollback (V, from code)

- `FirmwareFlasher.cpp` checks chip ID, board tag, size, checksum and SHA-256, then writes the inactive slot.
- `OtaBootSwitch` writes the boot selector with state NEW.
- Neither CrossPoint nor the SDK calls `mark_app_valid` or overrides `verifyRollbackLater`.
- The Arduino core, which has rollback enabled for this build (`CONFIG_APP_ROLLBACK_ENABLE=y` in the esp32s3 sdkconfig), marks a pending image valid inside `initArduino()` (`esp32-hal-misc.c:314-321`). That runs **before** `setup()`.

Consequence: an image that boots and then crashes in `setup()` has already been accepted, so the bootloader will not roll it back.

Pocket OS returns `true` from `verifyRollbackLater()` and confirms itself only after the screen has painted and the main loop has run for 3 seconds. A 90-second timer catches a start that hangs. After that, 3 crashes in a row within minutes of a start (crash, watchdog or timer) switch to the other slot, once its full image check passes. The counting is in `StartCount.h`, tested on the Mac. A missing SD card is neither counted nor confirmed. Code: `src/pocketos/core/BootGuard.cpp`. The crash switch is untested on a reader.

## Pocket OS structure

```
firmware/src/pocketos/
  core/   image check, boot guard, alerts, config on the SD card
  net/    Bridge: one background task for Wi-Fi, TLS, cache and outbox
  ui/     PocketList (a list from one request), PagedText (pages and buttons)
  apps/   Home, Chats, Briefing, Tasks, Notes, Articles, Files, Music, Prompter, Update, Jobs, Settings
```

Rules:

1. Changes to upstream files stay small and sit inside `#ifdef POCKETOS`: `main.cpp`, `ActivityManager.cpp`, `HomeActivity`, `SettingsActivity.cpp`, `FirmwareFlasher.cpp`, `OtaUpdater.cpp`.
2. Each app can be left out with `-DPOCKETOS_WITHOUT_<APP>`. Apps do not include each other.
3. Screens never wait for the network. They show the saved copy, then the answer.
4. Writes go to a temporary file, then rename.
5. `Bridge::release()` must run before sleep and before any screen that uses Wi-Fi itself, and never while holding the RenderLock.
6. CrossPoint's online updater is blocked. Its SD card updater appears only when the other slot no longer holds CrossPoint. Pocket OS's own update asks before it replaces CrossPoint.
   Articles and Jobs are left out of the normal build.
7. No AI on the device.

## Refresh policy

- Entering an app: full refresh.
- Moving within a list: fast refresh.
- After a set number of fast refreshes: one full refresh to clear ghosting. Start at 10 and tune from measurement U6.
- No timers that redraw while idle. Clock minutes update only when something else redraws.
- No animation.

## Interface

- 480 x 800 portrait, black on white, body text at least 24 px, touch rows at least 72 px high.
- Home shows date, battery, Wi-Fi, next event, sessions waiting on you, then a plain list of apps.
- Left and Right move the selection or page. The Home key opens Home. Power sleeps.
- Respect bezel insets T 9, R 7, B 3, L 7.

## Known upstream bugs to watch

#4829 Wi-Fi update from 2.0.0 fails, #4825 and #4154 ghosting, #4826 text visible through the sleep cover, #4741 extra full refreshes.

`HttpDownloader.cpp:29` calls `setInsecure()`, so upstream downloads do not check TLS certificates. Pocket OS must not send its token through that path. See COMMUNICATION.md.
