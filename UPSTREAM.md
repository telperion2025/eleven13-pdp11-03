# eleven13 and this repository

[eleven13](https://github.com/telperion2025/eleven13) is the master. What is wrong in a shared file is put right there first, and then carried across:

```sh
git -C ../eleven13 pull
tools/carry-across ../eleven13            # or another commit: tools/carry-across ../eleven13 COMMIT
make -C pascal all test-tools && uv run --extra dev pytest
```

`tools/carry-across` commits the shared files exactly as they are in eleven13, and merges that commit. Git remembers what was cut away or changed here, so only what is new in eleven13 comes over. If both have changed the same lines, git asks, as in every merge.

Two things follow from that:

- Merge pull requests here with a merge commit, not with "squash" or "rebase". Those lose the connection.
- The last commit with a line `Eleven13-commit:` tells the version: `git log -1 --grep='^Eleven13-commit: '`.

## The version it started from

Commit `82f2d95` of eleven13, with these pull requests, which were still open on 26 December 2026:

| Pull request | Commit | |
|---|---|---|
| [20](https://github.com/telperion2025/eleven13/pull/20) | `9941bf1` | VT100, VT52 and Tektronix 4010 windows |
| [21](https://github.com/telperion2025/eleven13/pull/21) | `bdd2a29` | the BCPL compiler |
| [22](https://github.com/telperion2025/eleven13/pull/22) | `82f2d95` | the art gallery; contains the other two |

## What is shared

[tools/shared-files](tools/shared-files) has the list. Of these:

- **The processor, bus, disk controllers and terminals** (`pascal/`) were cut down: no memory management, no separate floating-point processor, no commercial instructions, tapes or large disks. Comments there that name a file such as `pdp11/cpu/…` mean the Python version, in eleven13.
- **The VT100 and 4010 windows, BCPL, the gallery and the demonstration** are the same files. The floppies `bcpl.rx01`, `gallery.rx01` and `tekdem.rx01` are built in eleven13.
- **Only here** are the front panel (`pascal/src/panel.pas`), the machine's window (`pdp11/desk.py`) and the box of disks (`pdp11/disks.py`).

## Another floppy for the box

Put its image in a folder here, and add a line to `FLOPPIES` in `pdp11/disks.py`, with commands to try. The FORTRAN IV compiler that is being written for eleven13 can come that way.
