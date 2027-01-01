# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""
The PDP-11/03 while the power is on: the emulator as a separate process, without a window,
and the windows of the terminals at the other end of its serial lines.

The console is a VT100, a VT52 or a Tektronix 4010. A 4010 can also be on a second line,
beside a VT100 or VT52. A third line goes to the front panel (desk.py).
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from pdp11 import tek4010_window, vt100_window
from pdp11.serial_line import Line, SecondLine

if TYPE_CHECKING:  # pragma: no cover -- typing only
    import tkinter as tk

BREAK = b"\x05"                                 # Ctrl-E: see KEY_BREAK in terminals.pas

PASCAL = Path(__file__).resolve().parent.parent / "pascal"
ENGINE = PASCAL / "build" / "pdp1103"

TerminalWindow = vt100_window.Window | tek4010_window.Window

POLL_MS = 200
GAP = 12                                        # between two windows


@dataclass
class Session:
    command: Sequence[str]                      # the emulator and its disks
    console: str = "vt52"
    second: bool = False                        # a 4010 on the second line
    baud: int | None = None                     # of the 4010, or else of the console


class EngineError(Exception):
    """The emulator cannot be built. The message is for the user."""


def engine() -> str:
    """The emulator, built first if that is still to be done"""
    if shutil.which("fpc") and shutil.which("make"):
        done = subprocess.run(["make", "-C", PASCAL], capture_output=True, text=True, check=False)
        if done.returncode:
            raise EngineError("The emulator cannot be built:\n\n"
                              + (done.stdout + done.stderr)[-1500:])
    elif not ENGINE.exists():
        raise EngineError("The emulator has to be built once, with the Free Pascal compiler. "
                          "Install it with\n\n    brew install fpc\n\non a Mac, or with\n\n"
                          "    sudo apt install fpc\n\non Debian and Ubuntu, and switch the power "
                          "on again.")
    return str(ENGINE)


class Terminals:
    """The windows of one session. `ended` is called when it is over, with what went wrong,
    or with nothing."""

    def __init__(self, root: tk.Tk, session: Session, ended: Callable[[str], None]) -> None:

        self._root = root
        self._session = session
        self._ended = ended
        self._errors = tempfile.TemporaryFile()
        self._second = SecondLine() if session.second else None
        command = [*session.command, "--console", "raw"]
        if self._second is not None:
            command += ["--line2", self._second.device]
        self.panel = SecondLine()
        command += ["--panel", self.panel.device]
        self._line = Line(command, self._errors)
        self.exit_code: int | None = None

        self.windows: list[tk.Toplevel] = []
        widest = root.winfo_screenwidth() // 2 - GAP if session.second else None
        self.console = self._open(session.console, self._line, widest, 0)
        self.console.add_button("BREAK", lambda: self._line.send(BREAK))
        self.console.add_button("Power off", self.power_off)
        self.second_terminal: TerminalWindow | None = None
        if self._second is not None:
            self.second_terminal = self._open("4010", self._second, widest,
                                              root.winfo_screenwidth() // 2)
            self.windows[0].lift()
            self.windows[0].focus_force()
        root.after(POLL_MS, self._poll)

    def _open(self, kind: str, line: SecondLine, widest: int | None,
              left: int) -> TerminalWindow:
        import tkinter as tk

        top = tk.Toplevel(self._root)
        baud = self._session.baud
        window: TerminalWindow
        if kind == "4010":
            window = tek4010_window.Window(top, line, baud or tek4010_window.DEFAULT_BAUD,
                                           Path.cwd(), widest)
        else:
            if self._session.second or baud is None:
                baud = vt100_window.DEFAULT_BAUD
            window = vt100_window.Window(top, line, baud, kind == "vt52", widest)
        top.title(f"{top.title()} — PDP-11/03")
        if self._session.second:
            top.geometry(f"+{left}+{GAP}")
        top.protocol("WM_DELETE_WINDOW", self.power_off)
        self.windows.append(top)
        return window

    def type(self, text: str) -> None:
        """As if it had been typed on the console"""
        self._line.send(text.encode("ascii"))

    def power_off(self) -> None:
        from tkinter import messagebox

        if self._line.open and not messagebox.askokcancel(
                "Power off", "Switch the PDP-11/03 off?\n\nWhat is on its disks "
                "stays there. What is only in its memory is lost.",
                parent=self.windows[0]):
            return
        self.end()

    def _poll(self) -> None:
        if self.exit_code is not None:
            return
        if self._line.open:
            self._root.after(POLL_MS, self._poll)
        else:                                   # it has ended by itself
            self.end()

    def end(self) -> None:
        if self.exit_code is not None:
            return
        for window in self.windows:
            window.destroy()
        self._root.update_idletasks()
        self._line.close()
        if self._second is not None:
            self._second.close()
        self.panel.close()
        self.exit_code = self._line.wait(60.0)  # a snapshot takes a while
        self._errors.seek(0)
        message = self._errors.read().decode(errors="replace").strip()
        self._errors.close()
        if self.exit_code == 0:
            self._ended("")
        else:
            self._ended(message or f"The emulator ended with code {self.exit_code}.")
