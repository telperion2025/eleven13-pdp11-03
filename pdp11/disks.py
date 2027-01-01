# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""
The box of disks: what comes with the machine, and what the user has made.

The PDP-11 writes to its disks, so it never gets the originals. A disk from the box is
copied to my-disks/ when it is first used, and the copy is kept.
"""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import IO

ROOT = Path(__file__).resolve().parent.parent
MY_DISKS = ROOT / "my-disks"
_KIT = "RT-11 v4.0 BIN RX01 1-7 (ORIGINAL DISK)"
RT11_PACK = ROOT / "images" / "RTV4RK.00"
RT11_FLOPPY = ROOT / "images" / "RT-11_v4.0_ORIGINAL_DISKS" / _KIT / f"{_KIT}.img"

RX01_BYTES = 77 * 26 * 128
RK05_BYTES = 203 * 2 * 12 * 512
RK05_BYTES_OLD = 4879 * 512                     # written by early versions of eleven13
RL02_BYTES = 512 * 2 * 40 * 256


@dataclass(frozen=True)
class Disk:
    """One that comes with the machine. In `hints`, {dx} is the drive it is in."""

    file: str                       # in my-disks/
    label: str
    original: Path
    hints: tuple[tuple[str, str], ...] = ()     # what to type, and what happens


SYSTEM_HINTS = (("HELP", "RT-11's own help"), ("DIR", "what is on the system disk"),
                ("SHOW CONFIG", "what RT-11 makes of the machine"))

# To add a floppy, put its image in this repository and a line here.
FLOPPIES = (
    Disk("bcpl.rx01", "BCPL compiler", ROOT / "bcpl" / "bcpl.rx01",
         (("RUN {dx}:QUEENS", "the eight queens"),
          ("RUN {dx}:SURF", "a surface, on the 4010"),
          ("RUN {dx}:TREE", "plant trees with the crosshair"),
          ("RUN {dx}:BCPL {dx}:HELLO", "compile HELLO.BCP, then RUN {dx}:HELLO"))),
    Disk("gallery.rx01", "Art gallery", ROOT / "gallery" / "gallery.rx01",
         (("RUN {dx}:ART", "Nees, Molnár and Mohr on the 4010: answer 1, 2 or 3"),)),
    Disk("fortran.rx01", "FORTRAN IV", ROOT / "fortran" / "fortran.rx01",
         (("RUN {dx}:WAVE", "a surface on the 4010, computed in FORTRAN"),
          ("RUN {dx}:ROOTS", "solves cubic equations"),
          ("COPY {dx}:(FORTRA.SAV,FORLIB.OBJ) SY:", "install the compiler, needed once"),
          ("EXECUTE {dx}:WAVE/LINKLIBRARY:FORLIB", "then compile WAVE.FOR and run it"))),
    Disk("tekdem.rx01", "4010 demonstration", ROOT / "demos" / "tek4010" / "tekdem.rx01",
         (("RUN {dx}:TEKDEM", "three pictures, then draw with the crosshair"),)),
    Disk("rt11-v4.rx01", "RT-11 V4 system", RT11_FLOPPY,
         (("DIR {dx}:", "what is on it: enough to start without a cartridge"),)),
)
CARTRIDGES = (Disk("rt11-v4.rk05", "RT-11 V4", RT11_PACK, SYSTEM_HINTS),)


class DiskError(Exception):
    """To be shown to the user"""


def path_of(disk: Disk) -> str:
    return str(MY_DISKS / disk.file)


def known(path: str) -> Disk | None:
    """The disk from the box that this is the copy of"""
    if Path(path).parent != MY_DISKS:
        return None
    return next((disk for disk in FLOPPIES + CARTRIDGES if disk.file == Path(path).name), None)


def label(path: str) -> str:
    disk = known(path)
    return disk.label if disk else Path(path).stem


def fetch(path: str, again: bool = False) -> None:
    """Make the copy of a disk from the box if it is not there yet. `again` makes a new one,
    and what was written to the old one is lost."""
    disk = known(path)
    if disk is None or (Path(path).exists() and not again):
        return
    unfinished = Path(path).with_name(Path(path).name + ".unfinished")
    try:
        MY_DISKS.mkdir(exist_ok=True)
        shutil.copyfile(disk.original, unfinished)
        unfinished.replace(path)                # so that there is never half a disk
    except OSError as error:
        raise DiskError(f"{disk.label} cannot be copied: {error}") from error


def reserve() -> IO[bytes]:
    """Keep other copies of this program off my-disks/ until the file that this returns is
    closed. Two machines that write to the same disk would destroy it."""
    import fcntl  # here, because Windows does not have it

    try:
        MY_DISKS.mkdir(exist_ok=True)
        file = open(MY_DISKS / ".in-use", "wb")
    except OSError as error:
        raise DiskError(f"The folder for the disks cannot be used: {error}") from error
    try:
        fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as error:
        file.close()
        raise DiskError("Another PDP-11/03 is running with these disks. Switch it off "
                        "first.") from error
    return file


def same(path: str, other: str) -> bool:
    """Do both names stand for the same file?"""
    try:
        return path == other or os.path.samefile(path, other)
    except OSError:
        return False


def check(path: str) -> None:
    """Raise DiskError if the emulator cannot use the file."""
    if len(path.splitlines()) > 1:
        raise DiskError("A name with more than one line cannot be used.")
    try:
        with open(path, "rb"):
            pass
    except OSError as error:
        raise DiskError(f"{path} cannot be read: {error.strerror}") from error


def is_floppy(path: str) -> bool:
    try:
        return Path(path).stat().st_size == RX01_BYTES
    except OSError:
        return False


def my_folder() -> Path:
    """Where to put new disks: my-disks/, unless that cannot be made"""
    try:
        MY_DISKS.mkdir(exist_ok=True)
    except OSError:
        return Path.home()
    return MY_DISKS


def my_floppies() -> list[str]:
    """Those in my-disks/ that did not come from the box"""
    if not MY_DISKS.is_dir():
        return []
    return [str(path) for path in sorted(MY_DISKS.iterdir())
            if is_floppy(str(path)) and known(str(path)) is None]


def cartridge_option(path: str) -> str:
    """rk or rl: which drive a cartridge image is for"""
    file = Path(path)
    if not file.exists():
        return "rl" if ".rl" in file.name.lower() else "rk"
    size = file.stat().st_size
    if size == RX01_BYTES:
        raise DiskError(f"{file.name} is a floppy. It goes into one of the floppy drives.")
    if size == 0 or size > RL02_BYTES or size % 256:
        raise DiskError(f"{file.name} is not an RK05, RL01 or RL02 cartridge.")
    # RK05 images may end early. So may those of an RL, but those are nearly always named so.
    name = file.name.lower()
    if ".rl" in name or "rtv5rl" in name or size > RK05_BYTES_OLD:
        return "rl"
    if size % 512 or RK05_BYTES < size < RK05_BYTES_OLD:
        raise DiskError(f"{file.name} is not an RK05, RL01 or RL02 cartridge.")
    return "rk"


def make_blank(path: str, size: int) -> None:
    """An unformatted disk. RT-11's INITIALIZE makes it ready to use."""
    try:
        with open(path, "xb") as file:
            file.truncate(size)
    except FileExistsError as error:
        raise DiskError(f"{Path(path).name} exists already. It was not changed.") from error
    except OSError as error:
        raise DiskError(f"The disk cannot be made: {error}") from error
