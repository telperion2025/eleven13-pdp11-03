# PDP-11/03

A PDP-11/03 of 1975 for your desk, with two floppy drives, a disk cartridge, a DEC VT52 and a Tektronix 4010 beside it.

![The machine, its VT52, and the 4010 with a picture that the PDP-11 has drawn](docs/desk.png)

## Start

You need [uv](https://docs.astral.sh/uv), which brings Python along, and the Free Pascal compiler, which builds the emulator the first time.

On a Mac:

```sh
brew install uv fpc
git clone https://github.com/telperion2025/eleven13-pdp11-03
```

Then double-click `PDP-11-03.app` in that folder. You can drag it to the Dock, but it has to stay in the folder. On Linux, install `fpc` and `make`, and start it with `uv run pdp11-03`. That also works on a Mac.

Click on **DC ON**. The terminals appear and RT-11 starts. At its dot, type a command, or choose one from **Things to try**. RT-11 wants capitals: use Caps Lock.

## The machine

| | |
|---|---|
| **DC ON / OFF** | the power. What is on the disks stays, what is in memory is lost |
| **ENABLE / HALT** | HALT stops the processor, and the terminal shows the `@` of the console monitor. There, `P` and RETURN executes one instruction. Back on ENABLE, it goes on |
| **LTC ON / OFF** | the 60 Hz clock. Without it, time stands still for RT-11 |
| **RUN** lamp | on while the processor works |
| floppy drives **0** and **1** | click to change the floppy, also while the machine runs. RT-11 calls them DX0 and DX1. Drive 1 only works while there is a floppy in drive 0 |
| cartridge drive **DK** | RT-11 starts from here. Click to change the cartridge, with the power off. It takes RK05, RL01 and RL02 images |
| **Original speed** | about as fast as the real processor, and the clock then keeps exact time. Otherwise programs run as fast as your computer allows, and time runs ahead while they compute |

Without a cartridge, the machine starts from floppy 0. Put in the RT-11 V4 system floppy for that.

### The box of disks

| Floppy | |
|---|---|
| BCPL compiler | [a compiler that runs on the machine itself](bcpl/README.md), with example programs |
| Art gallery | [pictures after Georg Nees, Vera Molnár and Manfred Mohr](gallery/README.md), for the 4010 |
| FORTRAN IV | [a compiler close to DEC's](fortran/README.md), with drawing on the 4010 |
| 4010 demonstration | [three pictures, and drawing with the crosshair](demos/tek4010/README.md) |
| RT-11 V4 system | starts without a cartridge |

The machine works on copies of these, in the folder `my-disks`, and keeps them. Only one copy of the machine can use them at a time. **Fresh copy** in a drive's menu brings the original back. **New blank one** makes an empty floppy. Prepare it with `INITIALIZE DX1:` (or DX0), and it is ready for `COPY`.

## The terminals

The console is a VT52, a VT100 (three years younger than the rest) or the 4010 itself.

| VT52 and VT100 | |
|---|---|
| **BREAK** or Ctrl-E | stops the PDP-11 and gives the `@`. `P` and RETURN goes on |
| numeric keypad | the terminal's keypad, for RT-11's screen editors. Type `SET EDIT K52` on the VT52 or `SET EDIT KED` on the VT100, then `EDIT/CREATE NOTES.TXT` |
| Ctrl with a digit, period, comma, minus or Return | the same, for a keyboard without a keypad |
| **Keypad** | shows the keypad, to click on |

| 4010 | |
|---|---|
| **PAGE** | erases the screen. Nothing else does: the tube keeps what the beam has written |
| **RESET** | puts the cursor at the top left |
| **MAKE COPY** | saves the picture as `tek4010-copy-1.svg` in this folder |
| crosshair | appears when a program asks for a position. Move it with the mouse or the arrow keys, then press a key. A click is a space |

A program draws on the 4010 through the second serial line, at address 176500 and vector 300.

## What is in it

An LSI-11 processor with the EIS and FIS options (multiplication, division and floating point), 28K words of memory, two serial lines, the line clock, and the RX11, RK11 and RL11 disk controllers. The two disk controllers for cartridges are the Unibus ones, and an 11/03 of 1975 with RK05 drives would have had their Q-bus relatives.

The `@` prompt is a small monitor of its own. The real LSI-11's console, ODT, reacts to each key at once and has other commands.

The emulator is `pascal/build/pdp1103`, a program for a terminal. The window starts it, and it can be used alone: `make -C pascal`, then `pascal/build/pdp1103 --help`. It can also save and restore the whole machine (`--save`, `--restore`), and has a debugger (`--debug`).

## Where it comes from

This is the PDP-11/03 of [eleven13](https://github.com/telperion2025/eleven13), which also emulates larger PDP-11s and is where the shared parts are developed. [UPSTREAM.md](UPSTREAM.md) tells how a change there gets here, and which version this one has.

## Tests

```sh
make -C pascal all test-tools
uv run --extra dev pytest
```

The tests start RT-11, compile with BCPL and FORTRAN, look at the vectors that the gallery draws, change floppies and operate the switches. With a checkout of eleven13 next to this one (or named in `ELEVEN13`) that is built the same way, both emulators also run the same 3000 random programs and boots, and must end in the same state.

## Licence

Copyright (c) 2026 Andrew Christison, under the MIT licence: see [LICENSE](LICENSE). Other people's work in this repository keeps its own terms: see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
