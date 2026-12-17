# Build

Nothing here uploads to the reader. Commands are run from the project folder.

## Setup

PlatformIO here needs Python 3.10 to 3.14. With [uv](https://docs.astral.sh/uv/):

```sh
git submodule update --init --recursive
uv venv --python 3.13 .venv
uv pip install --python .venv/bin/python -r tools/requirements-build.txt
```

The toolchain is downloaded into `.pio-core/` in this project, so other PlatformIO projects are not affected.

## Firmware

```sh
sh tools/build_pocketos.sh device
```

This writes `build-output/pocketos/Pocket OS x.y.z.bin` and checks it: chip, board tag, size, checksum and hash. A first build took about 4 to 7 minutes on a Mac Studio, plus downloads.

**Never install `firmware.factory.bin`, `bootloader.bin` or `partitions.bin`.** The build makes these too, and they are unsafe on this device. Never use PlatformIO's upload or erase targets. `firmware/scripts/pocketos_guard.py` refuses them.

## Simulator

```sh
brew install sdl2
sh tools/build_pocketos.sh sim
.venv/bin/python tests/e2e/sim.py home "6000:SHOT:home;500:QUIT" --fresh
```

The last line runs the firmware's screens against the Mac service with invented data. The pictures go to `build-output/e2e/shots`. It needs `bridge/setup.sh` to have been run.

The simulator does not catch everything. Names that clash with Arduino macros, for example, only fail in the device build.

## Tests

```sh
PYTHONPATH=bridge bridge/.venv/bin/python -m pytest -q bridge/tests
python3 tests/firmware/test_guard.py
c++ -std=c++20 tests/firmware/start_count_test.cpp -o /tmp/start_count && /tmp/start_count
c++ -std=c++20 -DPOCKETOS tests/firmware/protected_paths_test.cpp -o /tmp/protected && /tmp/protected
```
