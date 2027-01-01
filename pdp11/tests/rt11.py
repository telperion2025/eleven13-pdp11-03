# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""The emulator without its windows, for the tests: a console to type on, and the panel"""

from __future__ import annotations

import shutil
import time
from pathlib import Path

from pdp11 import disks
from pdp11.graphics.tek4010 import Tek4010
from pdp11.serial_line import Line, SecondLine
from pdp11.session import engine

TIMEOUT = 20.0


def copy_of(name: str, folder: Path) -> Path:
    """A copy of one of the disks in the box"""
    disk = next(disk for disk in disks.FLOPPIES + disks.CARTRIDGES if disk.file == name)
    return Path(shutil.copyfile(disk.original, folder / name))


class Machine:
    def __init__(self, *arguments: str | Path) -> None:
        self.panel = SecondLine()
        self.graphics = SecondLine()
        self.tube = Tek4010(self.graphics.send)
        self.console = Line([engine(), "--console", "raw", "--panel", self.panel.device,
                             "--line2", self.graphics.device, *map(str, arguments)])
        self.text = ""
        self.panel_text = ""
        self._position = 0
        self._off = False

    def __enter__(self) -> Machine:
        return self

    def __exit__(self, *_: object) -> None:
        self.off()

    def off(self) -> int:
        if not self._off:
            self._off = True
            for line in (self.console, self.panel, self.graphics):
                line.close()
        return self.console.wait(30.0)

    def run(self, seconds: float = 0.0) -> None:
        """Let it work for a while"""
        end = time.monotonic() + seconds
        while True:
            self.text += self.console.receive(65536).replace(b"\0", b"").decode("latin-1")
            self.panel_text += self.panel.receive(65536).decode()
            for byte in self.graphics.receive(65536):
                self.tube.feed(byte)
            for line in (self.console, self.panel, self.graphics):
                line.flush()
            if time.monotonic() >= end:
                return
            time.sleep(0.003)

    def until(self, wanted: str) -> str:
        """What the console writes up to and with this"""
        end = time.monotonic() + TIMEOUT
        while (found := self.text.find(wanted, self._position)) < 0:
            assert time.monotonic() < end and self.console.open, \
                f"no {wanted!r} in {self.text[self._position:]!r}"
            self.run(0.003)
        start, self._position = self._position, found + len(wanted)
        return self.text[start:self._position]

    def boot(self) -> None:
        self.until("D 56=0\r\n\r\n.")

    def command(self, text: str, until: str = "\n.") -> str:
        self.console.send(text.encode() + b"\r")
        return self.until(until)

    def tell(self, line: str) -> None:
        """Do something at the panel, and give it time to notice"""
        self.panel.send(line.encode() + b"\n")
        self.run(0.2)
