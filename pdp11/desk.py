# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""
The PDP-11/03 as it stands on the desk: `pdp11-03` opens this window.

At the top is the processor's box with its lamps and switches, below it the two RX01 floppy
drives and a cartridge disk drive. A click on a drive changes what is in it; the floppies
also while the power is on. DC ON starts the machine and opens its terminals (session.py),
and the lamps show what the emulator reports on the panel line (panel.pas).

tkinter is imported late, so that most of the tests need neither it nor a screen.
"""

from __future__ import annotations

import json
import os
import platform
import time
from dataclasses import asdict, dataclass
from functools import partial
from pathlib import Path
from typing import IO, TYPE_CHECKING, Any

from pdp11 import disks
from pdp11.disks import Disk, DiskError

if TYPE_CHECKING:  # pragma: no cover -- typing only
    import tkinter as tk

    from pdp11.session import Terminals

SETUP_FILE = Path.home() / ".pdp11-03.json"
TERMINALS = {"vt52": "DEC VT52 (1975)", "vt100": "DEC VT100 (1978)",
             "4010": "Tektronix 4010 (1972), for text too"}


# -- what is in the drives ------------------------------------------------------------------

@dataclass
class Setup:
    """The paths are "" where there is no disk."""

    rx0: str = disks.path_of(disks.FLOPPIES[0])
    rx1: str = disks.path_of(disks.FLOPPIES[1])
    cartridge: str = disks.path_of(disks.CARTRIDGES[0])
    console: str = "vt52"
    second_4010: bool = True
    real_speed: bool = False
    clock: bool = True              # the LTC switch

    def arguments(self) -> list[str]:
        """The emulator's command line. Raises DiskError."""
        floppies = [self.rx0, self.rx1]
        if self.rx0 and self.rx1 and disks.same(self.rx0, self.rx1):
            raise DiskError(f"{disks.label(self.rx0)} cannot be in both drives.")
        for path in (*floppies, self.cartridge):
            if path and not Path(path).exists():
                raise DiskError(f"{path} has gone. Take the disk out, or choose another.")
            if path:
                disks.check(path)
        for path in floppies:
            if path and not disks.is_floppy(path):
                raise DiskError(f"{Path(path).name} is not an RX01 floppy.")
        arguments = [f"--rx={path}" for path in floppies]
        if self.cartridge:
            arguments.append(f"--{disks.cartridge_option(self.cartridge)}={self.cartridge}")
        return arguments + ["--throttle"] * self.real_speed


def load_setup(file: Path = SETUP_FILE) -> Setup:
    """The one of the last time, or a new one"""
    known = Setup()
    try:
        setup = Setup(**json.loads(file.read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        return known
    if setup.console in TERMINALS and all(type(value) is type(getattr(known, name))
                                          for name, value in asdict(setup).items()):
        return setup
    return known


def save_setup(setup: Setup, file: Path = SETUP_FILE) -> None:
    try:
        file.write_text(json.dumps(asdict(setup), indent=1), encoding="utf-8")
    except OSError:
        pass                        # then it is not remembered


def things_to_type(setup: Setup) -> list[tuple[str, str]]:
    """Commands for the disks that are in the drives, and what they do"""
    found: list[tuple[str, str]] = []
    for path, drive in ((setup.rx0, "DX0"), (setup.rx1, "DX1"), (setup.cartridge, "DK")):
        disk = disks.known(path) if path else None
        if disk is not None:
            found += [(command.format(dx=drive), effect.format(dx=drive))
                      for command, effect in disk.hints]
        elif path and drive != "DK":
            found += [(f"DIR {drive}:", f"what is on {disks.label(path)}"),
                      (f"INITIALIZE {drive}:", "make a blank floppy ready for use; it asks first")]
    return found


# -- the drawing ------------------------------------------------------------------------------

WIDTH, HEIGHT = 700, 236
CASE, BLACK, EDGE, WHITE = "#cdc7b8", "#1d1c1e", "#38363a", "#ece8dd"
STRIPE, STRIPE_2 = "#8e2a5c", "#c9502f"
LAMP_OFF, LAMP_ON = "#4a1713", "#ff4a2e"
PAPER, SLEEVE = "#f3ecd2", "#2c2b2e"
FONT = "Helvetica"
BUSY_TIME = 0.15                # how long a drive's lamp stays on, in seconds
POLL_MS = 40


@dataclass(frozen=True)
class Switch:
    name: str
    x: int
    up: str
    down: str


SWITCHES = (Switch("power", 505, "DC ON", "OFF"), Switch("run", 575, "ENABLE", "HALT"),
            Switch("clock", 645, "LTC ON", "OFF"))
SWITCH_Y = 74
# Name in Setup, its name on the panel line, its label, and its place
DRIVES = (("rx0", "RX0", "0", (26, 132, 231, 218)), ("rx1", "RX1", "1", (239, 132, 444, 218)),
          ("cartridge", "HD", "DK", (460, 132, 674, 218)))


class Desk:
    """The window"""

    def __init__(self, root: tk.Tk, setup: Setup) -> None:
        import tkinter as tk
        from tkinter import ttk

        self._root = root
        self.setup = setup
        self.terminals: Terminals | None = None
        self.running = False                    # the RUN lamp
        self.halt = False                       # the HALT switch
        self._received = b""
        self._reserved: IO[bytes] | None = None     # my-disks/, while the power is on
        self._busy: dict[str, float] = {}
        self._lamps: dict[str, int] = {}

        root.title("PDP-11/03")
        root.configure(bg=CASE)
        root.resizable(False, False)
        root.protocol("WM_DELETE_WINDOW", self.quit)
        if root.tk.call("tk", "windowingsystem") == "aqua":
            root.createcommand("tk::mac::Quit", self.quit)
        self._canvas = tk.Canvas(root, width=WIDTH, height=HEIGHT, bg=CASE, highlightthickness=0)
        self._canvas.pack()
        self._menu = tk.Menu(root, tearoff=False)

        below = ttk.Frame(root, padding=(14, 8))
        below.pack(fill=tk.BOTH, expand=True)
        below.columnconfigure(3, weight=1)
        self._console = ttk.Combobox(below, values=list(TERMINALS.values()), state="readonly",
                                     width=19)
        self._console.current(list(TERMINALS).index(setup.console))
        self._console.bind("<<ComboboxSelected>>", lambda _event: self._choose_terminals())
        self._console.grid(row=0, column=0, sticky="w")
        self._second = tk.BooleanVar(root, setup.second_4010)
        self._second_box = ttk.Checkbutton(below, text="and a Tektronix 4010",
                                           variable=self._second, command=self._choose_terminals)
        self._second_box.grid(row=0, column=1, padx=12)
        self._real_speed = tk.BooleanVar(root, setup.real_speed)
        ttk.Checkbutton(below, text="Original speed", variable=self._real_speed,
                        command=self._choose_speed).grid(row=0, column=2)
        self._to_try = ttk.Menubutton(below, text="Things to try", takefocus=False)
        self._commands = tk.Menu(self._to_try, tearoff=False)
        self._to_try.configure(menu=self._commands)
        self._to_try.grid(row=0, column=3, sticky="e")
        self._advice = ttk.Label(below)
        self._advice.grid(row=1, column=0, columnspan=4, sticky="w", pady=(8, 0))
        self._draw()
        self._choose_terminals()
        root.after(POLL_MS, self._poll)

    # -- drawing -------------------------------------------------------------------------------
    def _draw(self) -> None:
        canvas = self._canvas
        canvas.delete("all")
        canvas.create_rectangle(16, 14, WIDTH - 16, 112, fill=BLACK, outline=EDGE, width=2)
        canvas.create_rectangle(16, 92, WIDTH - 16, 99, fill=STRIPE, outline="")
        canvas.create_rectangle(16, 99, WIDTH - 16, 103, fill=STRIPE_2, outline="")
        canvas.create_text(36, 53, text="PDP-11/03", anchor="w", fill=WHITE,
                           font=(FONT, -34, "bold"))
        self._lamp("DC", 410, 58, "DC ON")
        self._lamp("RUN", 455, 58, "RUN")
        for switch in SWITCHES:
            self._draw_switch(switch)

        canvas.create_rectangle(16, 122, 453, 228, fill=BLACK, outline=EDGE, width=2)
        canvas.create_rectangle(451, 122, WIDTH - 16, 228, fill=BLACK, outline=EDGE, width=2)
        for name, line_name, number, place in DRIVES:
            self._draw_drive(name, line_name, number, place)
        self._light()
        self._show_advice()

    def _lamp(self, name: str, x: int, y: int, label: str) -> None:
        self._lamps[name] = self._canvas.create_oval(x - 6, y - 6, x + 6, y + 6, fill=LAMP_OFF,
                                                     outline=EDGE)
        if label:
            self._canvas.create_text(x, y - 18, text=label, fill=WHITE, font=(FONT, -10))

    def _draw_switch(self, switch: Switch) -> None:
        canvas, x, tag = self._canvas, switch.x, f"switch-{switch.name}"
        up = {"power": self.terminals is not None, "run": not self.halt,
              "clock": self.setup.clock}[switch.name]
        canvas.create_text(x, 27, text=switch.up, fill=WHITE, font=(FONT, -10), tags=tag)
        canvas.create_text(x, SWITCH_Y + 6, text=switch.down, fill=WHITE, font=(FONT, -10),
                           tags=tag)
        canvas.create_rectangle(x - 13, 36, x + 13, 70, fill=EDGE, outline="#59565c", tags=tag)
        top = 39 if up else 52
        canvas.create_rectangle(x - 10, top, x + 10, top + 15, fill=WHITE, outline="", tags=tag)
        canvas.tag_bind(tag, "<Button-1>", lambda _event: self.flip(switch.name))
        self._pointer(tag)

    def _draw_drive(self, name: str, line_name: str, number: str,
                    place: tuple[int, int, int, int]) -> None:
        canvas, tag = self._canvas, f"drive-{name}"
        left, top, right, bottom = place
        path = getattr(self.setup, name)
        canvas.create_rectangle(*place, fill=EDGE, outline="#59565c", tags=tag)
        canvas.create_text(left + 16, top + 14, text=number, fill=WHITE, font=(FONT, -13, "bold"),
                           tags=tag)
        self._lamp(line_name, right - 16, top + 14, "")
        middle = (left + right) // 2
        kind = self._cartridge_kind() if name == "cartridge" else "RX01"
        canvas.create_text(left + 34, top + 14, text=kind, fill=WHITE, anchor="w",
                           font=(FONT, -9), tags=tag)
        if name == "cartridge":
            canvas.create_rectangle(left + 12, top + 28, right - 12, bottom - 10, fill="#101012",
                                    outline="#59565c", tags=tag)
            if path:
                self._label(left + 24, top + 37, right - 24, bottom - 19, path, tag)
            else:
                self._empty(middle, (top + 18 + bottom) // 2, "no cartridge", tag)
        else:
            canvas.create_rectangle(left + 12, bottom - 26, right - 12, bottom - 16, fill="#101012",
                                    outline="#59565c", tags=tag)
            if path:
                canvas.create_rectangle(left + 20, bottom - 56, right - 20, bottom - 21,
                                        fill=SLEEVE, outline="#6a676e", tags=tag)
                self._label(left + 28, bottom - 51, right - 28, bottom - 29, path, tag)
            else:
                self._empty(middle, bottom - 40, "empty", tag)
        canvas.tag_bind(tag, "<Button-1>", partial(self._open_drive, name))
        self._pointer(tag)

    def _cartridge_kind(self) -> str:
        path = self.setup.cartridge
        try:
            return "RL02" if path and disks.cartridge_option(path) == "rl" else "RK05"
        except DiskError:
            return ""

    def _label(self, left: int, top: int, right: int, bottom: int, path: str, tag: str) -> None:
        self._canvas.create_rectangle(left, top, right, bottom, fill=PAPER, outline="", tags=tag)
        self._canvas.create_text((left + right) // 2, (top + bottom) // 2, fill="#23305e",
                                 text=disks.label(path)[:20], font=(FONT, -12, "bold"), tags=tag)

    def _empty(self, x: int, y: int, text: str, tag: str) -> None:
        self._canvas.create_text(x, y, text=text, fill="#a09c94", font=(FONT, -11), tags=tag)

    def _pointer(self, tag: str) -> None:
        canvas = self._canvas
        canvas.tag_bind(tag, "<Enter>", lambda _event: canvas.configure(cursor="hand2"))
        canvas.tag_bind(tag, "<Leave>", lambda _event: canvas.configure(cursor=""))

    def _light(self) -> None:
        now = time.monotonic()
        lit = {name for name, until in self._busy.items() if now < until}
        if self.terminals is not None:
            lit.add("DC")
        if self.running:
            lit.add("RUN")
        for name, item in self._lamps.items():
            self._canvas.itemconfigure(item, fill=LAMP_ON if name in lit else LAMP_OFF)

    def _show_advice(self) -> None:
        on = self.terminals is not None
        has_system = bool(self.setup.cartridge or self.setup.rx0)
        if not on:
            advice = ("Click on a drive to change its disk, and on DC ON to start." if has_system
                      else "There is nothing to start from: put a system disk in a drive.")
        elif not self.running and not has_system:
            advice = "The @ is the PDP-11's own monitor. 1000/ and RETURN shows location 1000."
        elif not self.running:
            advice = ("The PDP-11 has halted. P and RETURN executes one instruction. To go on, "
                      "switch to ENABLE first." if self.halt else
                      "The PDP-11 has halted. After the @, type P and RETURN to go on.")
        elif self.setup.rx1 and not self.setup.rx0:
            advice = "Drive 1 only works with a floppy in drive 0: the controller checks that."
        else:
            advice = "At RT-11's dot, type a command, or choose one from Things to try."
        self._advice.configure(text=advice)
        self._to_try.state(["!disabled" if on and self.running else "disabled"])
        self._commands.delete(0, "end")
        for command, effect in things_to_type(self.setup):
            self._commands.add_command(label=f"{command}   ({effect})",
                                       command=partial(self._type, command))

    # -- switches ------------------------------------------------------------------------------
    def flip(self, name: str) -> None:
        if name == "power":
            if self.terminals is None:
                self.power_on()
            else:
                self.terminals.power_off()
            return
        if name == "run":
            self.halt = not self.halt
            self._tell(f"HALT {self.halt:d}")
        else:
            self.setup.clock = not self.setup.clock
            self._tell(f"LTC {self.setup.clock:d}")
        self._draw()

    def power_on(self) -> None:
        from pdp11.session import EngineError, Session, Terminals, engine

        setup = self.setup
        self._canvas.configure(cursor="watch")
        self._root.update_idletasks()
        reserved = None
        try:
            reserved = disks.reserve()
            for path in (setup.rx0, setup.rx1, setup.cartridge):
                disks.fetch(path)
            session = Session([engine(), *setup.arguments()], setup.console, self._has_second())
            self.terminals = Terminals(self._root, session, self._ended)
        except (DiskError, EngineError, OSError) as error:
            if reserved is not None:
                reserved.close()
            self._complain(str(error))
            return
        finally:
            self._canvas.configure(cursor="")
        self._reserved = reserved
        self._tell(f"LTC {setup.clock:d}")
        self._tell(f"HALT {self.halt:d}")
        save_setup(setup)
        self._choose_terminals()
        self._draw()
        self._move_below(self.terminals.windows[0])

    def _move_below(self, terminal: tk.Toplevel) -> None:
        """Out of the way of the terminals, as far as the screen allows"""
        root = self._root
        root.update_idletasks()
        title_bar = 30
        top = terminal.winfo_y() + terminal.winfo_reqheight() + title_bar
        lowest = root.winfo_screenheight() - root.winfo_reqheight() - 2 * title_bar
        root.geometry(f"+{max(terminal.winfo_x(), 0)}+{max(min(top, lowest), 0)}")

    def _ended(self, message: str) -> None:
        self.terminals = None
        self.running = False
        self._received = b""
        if self._reserved is not None:
            self._reserved.close()
            self._reserved = None
        self._choose_terminals()
        self._draw()
        self._root.lift()
        if message:
            self._complain(message[-2000:])

    def quit(self) -> None:
        if self.terminals is not None:
            self.terminals.power_off()
        if self.terminals is None:              # and not if the user would rather go on
            save_setup(self.setup)
            self._root.quit()

    def _tell(self, line: str) -> None:
        if self.terminals is not None:
            self.terminals.panel.send(line.encode() + b"\n")

    def _type(self, command: str) -> None:
        if self.terminals is not None:
            self.terminals.type(command + "\r")
            self.terminals.windows[0].lift()
            self.terminals.windows[0].focus_force()

    def _choose_terminals(self) -> None:
        self.setup.console = list(TERMINALS)[self._console.current()]
        self.setup.second_4010 = self._second.get()
        on = self.terminals is not None         # then they stay as they are
        self._console.state(["disabled" if on else "!disabled"])
        self._second_box.state(["disabled" if on or self.setup.console == "4010"
                                else "!disabled"])

    def _has_second(self) -> bool:
        return self.setup.second_4010 and self.setup.console != "4010"

    def _choose_speed(self) -> None:
        self.setup.real_speed = self._real_speed.get()
        self._tell(f"REAL {self.setup.real_speed:d}")

    # -- lamps ---------------------------------------------------------------------------------
    def _poll(self) -> None:
        if self.terminals is not None:
            self.terminals.panel.flush()
            self._received += self.terminals.panel.receive(4096)
            *lines, self._received = self._received.split(b"\n")
            for line in lines:
                self._heard(line.decode(errors="replace"))
        self._light()
        self._root.after(POLL_MS, self._poll)

    def _heard(self, line: str) -> None:
        name, _, value = line.partition(" ")
        if name == "RUN":
            self.running = value == "1"
            self._show_advice()
        elif name == "ERROR":
            self._complain(value)
        else:
            self._busy[name] = time.monotonic() + BUSY_TIME

    # -- drives --------------------------------------------------------------------------------
    def _open_drive(self, name: str, event: tk.Event[tk.Misc]) -> None:
        if name == "cartridge" and self.terminals is not None:
            self._complain("The drive is locked while the power is on. Floppies can be changed "
                           "at any time.")
            return
        self.fill_menu(name)
        self._menu.tk_popup(event.x_root, event.y_root)

    def fill_menu(self, name: str) -> tk.Menu:
        """What can go into this drive"""
        menu, current = self._menu, getattr(self.setup, name)
        menu.delete(0, "end")
        box = disks.CARTRIDGES if name == "cartridge" else disks.FLOPPIES
        for disk in box:
            self._offer(name, disks.path_of(disk), disk)
        if name != "cartridge":
            mine = disks.my_floppies()
            if mine:
                menu.add_separator()
            for path in mine:
                self._offer(name, path)
        menu.add_separator()
        menu.add_command(label="Another…", command=partial(self._choose_file, name))
        menu.add_command(label="New blank one…", command=partial(self._new_blank, name))
        if current:
            menu.add_separator()
            if disks.known(current):
                menu.add_command(label=f"Fresh copy of {disks.label(current)}…",
                                 command=partial(self._renew, name))
            menu.add_command(label="Take it out", command=partial(self.insert, name, ""))
        return menu

    def _offer(self, name: str, path: str, disk: Disk | None = None) -> None:
        elsewhere = {"rx0": self.setup.rx1, "rx1": self.setup.rx0}.get(name) == path
        mark = "✓ " if getattr(self.setup, name) == path else "    "
        self._menu.add_command(label=mark + (disk.label if disk else disks.label(path)),
                               state="disabled" if elsewhere else "normal",
                               command=partial(self.insert, name, path))

    def insert(self, name: str, path: str) -> None:
        """Put a disk into a drive, or take out the one that is there."""
        try:
            if path:
                disks.fetch(path)
                disks.check(path)
                if name == "cartridge":
                    disks.cartridge_option(path)
                elif not disks.is_floppy(path):
                    raise DiskError(f"{Path(path).name} is not an RX01 floppy: those have "
                                    f"{disks.RX01_BYTES} bytes.")
                elif disks.same(path, self.setup.rx1 if name == "rx0" else self.setup.rx0):
                    raise DiskError(f"{disks.label(path)} is in the other drive.")
        except DiskError as error:
            self._complain(str(error))
            return
        setattr(self.setup, name, path)
        if name != "cartridge":
            self._tell(f"{name.upper()} {path}" if path else name.upper())
        self._draw()
        if path and not os.access(path, os.W_OK):
            self._complain(f"{disks.label(path)} is read-only. The PDP-11 can write to it, but "
                           "that is lost when the disk is taken out or the power goes off.")

    def _choose_file(self, name: str) -> None:
        from tkinter import filedialog
        path = filedialog.askopenfilename(parent=self._root, title="A disk image")
        if path:
            self.insert(name, path)

    def _new_blank(self, name: str) -> None:
        from tkinter import filedialog
        ending, size = (".rk05", disks.RK05_BYTES) if name == "cartridge" \
            else (".rx01", disks.RX01_BYTES)
        path = filedialog.asksaveasfilename(parent=self._root, title="A name for the new disk",
                                            initialdir=disks.my_folder(), defaultextension=ending,
                                            confirmoverwrite=False)
        if not path:
            return
        try:
            disks.make_blank(path, size)
        except DiskError as error:
            self._complain(str(error))
            return
        self.insert(name, path)

    def _renew(self, name: str) -> None:
        from tkinter import messagebox
        path = getattr(self.setup, name)
        if not messagebox.askokcancel(
                "Fresh copy", f"Replace {disks.label(path)} by a fresh copy?\n\nWhat has been "
                "written to it since is lost.", icon="warning", parent=self._root):
            return
        try:
            disks.fetch(path, again=True)
        except DiskError as error:
            self._complain(str(error))
        self.insert(name, path)

    def _complain(self, message: str) -> None:
        from tkinter import messagebox
        messagebox.showerror("PDP-11/03", message, parent=self._root)


def main() -> int:
    try:
        import tkinter as tk
    except ImportError as error:
        version = ".".join(platform.python_version_tuple()[:2])
        raise SystemExit(f"Python {version} here has no tkinter, which draws the windows. On a "
                         f"Mac with Homebrew: brew install python-tk@{version}\nOn Debian and "
                         "Ubuntu: sudo apt install python3-tk") from error
    try:
        root: Any = tk.Tk()
    except tk.TclError as error:
        raise SystemExit(f"This needs a screen: {error}. In a terminal, use the emulator itself: "
                         "pascal/build/pdp1103 --help") from error
    desk = Desk(root, load_setup())
    try:
        root.mainloop()
    except KeyboardInterrupt:
        if desk.terminals is not None:
            desk.terminals.end()
    root.destroy()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
