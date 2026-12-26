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

The commits below, from pull requests that were still open on 26 December 2026. Commit `d31cfe8`, on eleven13's branch `claude/project-thread-v5ilqz`, puts them together. The next ones there are fixes: `3b43db2` for a terminal that closes on macOS, `f31c2e0` for the RL11 controller, and `6ebe4f4`, which merges `0b3a652` of pull request 21, for the BCPL compiler, and `20ce088` for the clock while RT-11 waits. They are in [pull request 23](https://github.com/telperion2025/eleven13/pull/23).

| Pull request | Commit | |
|---|---|---|
| [20](https://github.com/telperion2025/eleven13/pull/20) | `9941bf1` | VT100, VT52 and Tektronix 4010 windows |
| [21](https://github.com/telperion2025/eleven13/pull/21) | `5384ea7` | the BCPL and FORTRAN IV compilers |
| [22](https://github.com/telperion2025/eleven13/pull/22) | `82f2d95` | the art gallery |

## What is shared

[tools/shared-files](tools/shared-files) has the list. Of these:

- **The processor, bus, disk controllers and terminals** (`pascal/`) were cut down: no memory management, no separate floating-point processor, no commercial instructions, tapes or large disks. Comments there that name a file such as `pdp11/cpu/…` mean the Python version, in eleven13.
- **The VT100 and 4010 windows, BCPL, FORTRAN, the gallery and the demonstration** are the same files. The floppies `bcpl.rx01`, `fortran.rx01`, `gallery.rx01` and `tekdem.rx01` are built in eleven13.
- **Only here** are the front panel (`pascal/src/panel.pas`), the machine's window (`pdp11/desk.py`) and the box of disks (`pdp11/disks.py`).

## Another floppy for the box

Put its image in a folder here, and add a line to `FLOPPIES` in `pdp11/disks.py`, with commands to try.
