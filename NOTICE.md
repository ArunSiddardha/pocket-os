# Other people's work in Pocket OS

| Part | Where | Licence |
|---|---|---|
| [CrossPoint Reader](https://github.com/crosspoint-reader/crosspoint-reader), the e-reader and the base of the firmware | `firmware/` | MIT |
| [FreeInk SDK](https://github.com/Free-Ink/freeink-sdk), display, touch, power and storage drivers | `firmware/freeink-sdk/` | MIT |
| [CrossPoint simulator](https://github.com/crosspoint-reader/crosspoint-simulator), changed as listed in `POCKETOS_CHANGES.md` | `tools/simulator/` | MIT |
| [Lucide](https://lucide.dev) icons, some from Feather | `firmware/src/pocketos/ui/` | ISC and MIT |

The firmware build also downloads libraries. Most are MIT or Apache 2.0. Two are not:

- **wolfSSL** is under GPL version 2 or later.
- **WebSockets** is under LGPL 2.1.

The source here is MIT. A compiled firmware image contains wolfSSL, so anyone who passes an image on must follow the GPL for it. Because of the Apache 2.0 libraries, that means version 3. In practice: share the image together with the complete source it was built from.

Pocket OS is not made or endorsed by Xteink, CrossPoint, Anthropic or Spotify. Their names belong to them.
