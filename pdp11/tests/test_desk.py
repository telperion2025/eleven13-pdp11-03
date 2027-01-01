# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""The box of disks and the machine's window. The window needs a screen."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from pdp11 import desk, disks
from pdp11.desk import Desk, Setup
from pdp11.graphics.tek4010 import Vector
from pdp11.tek4010_window import Window as Tek4010Window
from pdp11.vt100_window import Window as VT100Window

if TYPE_CHECKING:
    import tkinter as tk


@pytest.fixture(autouse=True)
def my_disks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "my-disks"
    monkeypatch.setattr(disks, "MY_DISKS", folder)
    monkeypatch.setattr(desk, "save_setup", lambda _setup: None)
    return folder


def new_setup() -> Setup:
    """Setup's own defaults were made before my_disks"""
    return Setup(rx0=disks.path_of(disks.FLOPPIES[0]), rx1=disks.path_of(disks.FLOPPIES[1]),
                 cartridge=disks.path_of(disks.CARTRIDGES[0]))


# -- disks ------------------------------------------------------------------------------------

def test_everything_in_the_box_is_there() -> None:
    for disk in disks.FLOPPIES + disks.CARTRIDGES:
        path = disks.path_of(disk)
        disks.fetch(path)
        assert disks.known(path) == disk and disks.label(path) == disk.label
        assert disks.is_floppy(path) == (disk in disks.FLOPPIES)
    assert disks.my_floppies() == []


def test_the_copy_is_kept_until_a_fresh_one_is_asked_for() -> None:
    disk = disks.FLOPPIES[0]
    path = Path(disks.path_of(disk))
    disks.fetch(str(path))
    path.write_bytes(bytes(disks.RX01_BYTES))
    disks.fetch(str(path))
    assert not any(path.read_bytes())
    disks.fetch(str(path), again=True)
    assert path.read_bytes() == disk.original.read_bytes()


def test_a_blank_disk_never_replaces_another(my_disks: Path) -> None:
    my_disks.mkdir()
    mine = my_disks / "mine.rx01"
    disks.make_blank(str(mine), disks.RX01_BYTES)
    assert disks.my_floppies() == [str(mine)]
    with pytest.raises(disks.DiskError):
        disks.make_blank(str(mine), disks.RX01_BYTES)


def test_a_copy_that_fails_leaves_nothing_behind(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(_source: Path, target: Path) -> None:
        target.write_bytes(b"half a disk")
        raise OSError("No space left on device")

    path = disks.path_of(disks.FLOPPIES[0])
    with monkeypatch.context() as patch:
        patch.setattr("shutil.copyfile", fail)
        with pytest.raises(disks.DiskError):
            disks.fetch(path)
    assert not Path(path).exists()
    disks.fetch(path)
    assert disks.is_floppy(path)


def test_only_one_machine_at_a_time_uses_the_disks() -> None:
    first = disks.reserve()
    with pytest.raises(disks.DiskError, match="Another"):
        disks.reserve()
    first.close()
    disks.reserve().close()


def test_cartridges(tmp_path: Path) -> None:
    for name, size, option in (("a.dsk", disks.RK05_BYTES, "rk"), ("b.dsk", 5242880, "rl"),
                               ("c.rl02", 512, "rl"), ("d.dsk", disks.RL02_BYTES, "rl")):
        disks.make_blank(str(tmp_path / name), size)
        assert disks.cartridge_option(str(tmp_path / name)) == option
    for name, size in (("floppy", disks.RX01_BYTES), ("empty", 0), ("odd", 1001),
                       ("odd.rk05", 256 * 1001), ("large.rk05", disks.RK05_BYTES + 512)):
        disks.make_blank(str(tmp_path / name), size)
        with pytest.raises(disks.DiskError):
            disks.cartridge_option(str(tmp_path / name))


# -- the setup ----------------------------------------------------------------------------------

def test_arguments() -> None:
    setup = new_setup()
    with pytest.raises(disks.DiskError):
        setup.arguments()                       # not copied yet
    for path in (setup.rx0, setup.rx1, setup.cartridge):
        disks.fetch(path)
    assert setup.arguments() == [f"--rx={setup.rx0}", f"--rx={setup.rx1}",
                                 f"--rk={setup.cartridge}"]
    setup.rx0, setup.cartridge, setup.real_speed = "", "", True
    assert setup.arguments() == ["--rx=", f"--rx={setup.rx1}", "--throttle"]


def test_one_floppy_cannot_be_in_both_drives(tmp_path: Path) -> None:
    setup = new_setup()
    for path in (setup.rx0, setup.rx1, setup.cartridge):
        disks.fetch(path)
    link = tmp_path / "link.rx01"
    link.symlink_to(setup.rx0)
    setup.rx1 = str(link)
    with pytest.raises(disks.DiskError, match="both"):
        setup.arguments()


def test_the_setup_is_remembered(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.undo()
    file = tmp_path / "setup.json"
    assert desk.load_setup(file) == Setup()
    setup = Setup(rx0="", console="4010", real_speed=True)
    desk.save_setup(setup, file)
    assert desk.load_setup(file) == setup
    for damaged in ("", "[]", '{"console": "vt05"}', '{"rx0": 3}', '{"tape": ""}'):
        file.write_text(damaged)
        assert desk.load_setup(file) == Setup()


def test_things_to_type(tmp_path: Path) -> None:
    setup = new_setup()
    setup.rx1 = str(tmp_path / "mine.rx01")
    commands = [command for command, _ in desk.things_to_type(setup)]
    assert "RUN DX0:QUEENS" in commands and "DIR DX1:" in commands and "SHOW CONFIG" in commands
    assert desk.things_to_type(Setup(rx0="", rx1="", cartridge="")) == []


# -- the window -----------------------------------------------------------------------------------

@pytest.fixture
def window(monkeypatch: pytest.MonkeyPatch) -> Iterator[Desk]:
    tkinter = pytest.importorskip("tkinter")
    try:
        root = tkinter.Tk()
    except tkinter.TclError as error:
        pytest.skip(f"no screen: {error}")
    monkeypatch.setattr("tkinter.messagebox.askokcancel", lambda *_args, **_options: True)
    window = Desk(root, new_setup())
    _complaints[id(window)] = []
    monkeypatch.setattr(window, "_complain", lambda message: complaints(window).append(message))
    yield window
    if window.terminals is not None:
        window.terminals.end()
    root.destroy()


_complaints: dict[int, list[str]] = {}


def complaints(window: Desk) -> list[str]:
    return _complaints[id(window)]


def wait_for(window: Desk, condition: Callable[[], bool]) -> None:
    root: tk.Tk = window._root
    end = time.monotonic() + 60
    while not condition():
        assert time.monotonic() < end, "timed out"
        root.update()
        time.sleep(0.003)


def test_a_session(window: Desk) -> None:
    window.flip("power")
    assert complaints(window) == []
    terminals = window.terminals
    assert terminals is not None
    vt52, tek4010 = terminals.console, terminals.second_terminal
    assert isinstance(vt52, VT100Window) and isinstance(tek4010, Tek4010Window)

    def at_the_dot() -> bool:
        return vt52.terminal.text()[vt52.terminal.cursor.row] == "."

    def written(text: str) -> bool:
        return any(text in line for line in vt52.terminal.text())

    wait_for(window, lambda: written(".D 56=0") and at_the_dot())
    assert window.running

    window.insert("rx1", str(disks.MY_DISKS / "tekdem.rx01"))
    window._type("DIR DX1:")
    wait_for(window, lambda: written("TEKDEM") and at_the_dot())
    window.insert("rx1", window.setup.rx0)
    window.insert("rx1", window.setup.cartridge)
    assert len(complaints(window)) == 2         # in the other drive, and not a floppy

    window._type("RUN DX0:SURF")
    wait_for(window, lambda: sum(isinstance(mark, Vector)
                                 for mark in tek4010.terminal.stored) > 100)
    window.flip("run")
    wait_for(window, lambda: not window.running)
    window.flip("run")
    window.flip("power")
    assert window.terminals is None and not window.running and terminals.exit_code == 0


def test_disks_that_cannot_be_used(window: Desk, tmp_path: Path,
                                  monkeypatch: pytest.MonkeyPatch) -> None:
    before = window.setup.rx0
    window.insert("rx0", str(tmp_path / "missing.rx01"))
    window.insert("rx0", str(tmp_path))
    disks.fetch(window.setup.rx1)
    (tmp_path / "link").symlink_to(window.setup.rx1)
    window.insert("rx0", str(tmp_path / "link"))
    two_lines = tmp_path / "two\nlines"
    disks.make_blank(str(two_lines), disks.RX01_BYTES)
    window.insert("rx0", str(two_lines))
    assert len(complaints(window)) == 4 and window.setup.rx0 == before

    blank = tmp_path / "é blank .rx01"
    disks.make_blank(str(blank), disks.RX01_BYTES)
    monkeypatch.setattr("os.access", lambda _path, _mode: False)
    window.insert("rx0", str(blank))
    assert "read-only" in complaints(window)[-1] and window.setup.rx0 == str(blank)


def test_power_on_with_a_disk_that_has_gone(window: Desk, tmp_path: Path) -> None:
    window.setup.rx0 = str(tmp_path / "gone.rx01")
    window.flip("power")
    assert window.terminals is None and "gone" in complaints(window)[0]
    window.insert("rx0", "")
    window.flip("power")                    # and the disks are not reserved any more
    assert window.terminals is not None and len(complaints(window)) == 1


def test_a_second_machine(window: Desk) -> None:
    other = disks.reserve()
    window.flip("power")
    assert window.terminals is None and "Another" in complaints(window)[0]
    other.close()
    for _ in range(3):
        window.flip("power")
        assert window.terminals is not None
        wait_for(window, lambda: window.running)
        window.flip("power")
        assert window.terminals is None
    assert len(complaints(window)) == 1


def test_an_emulator_that_dies(window: Desk) -> None:
    window.flip("power")
    assert window.terminals is not None
    wait_for(window, lambda: window.running)
    window.terminals._line.process.kill()
    wait_for(window, lambda: window.terminals is None)
    assert complaints(window) == ["The emulator ended with code -9."]
    window.flip("power")
    assert window.terminals is not None


def test_switched_on_at_halt_without_a_disk(window: Desk) -> None:
    for name in ("rx0", "rx1", "cartridge"):
        window.insert(name, "")
    window.flip("run")
    window.flip("power")
    assert window.terminals is not None and complaints(window) == []
    vt52 = window.terminals.console
    assert isinstance(vt52, VT100Window)
    wait_for(window, lambda: any("@" in line for line in vt52.terminal.text()))
    assert not window.running


def test_the_menu_of_a_drive(window: Desk) -> None:
    def entries(name: str) -> dict[str, str]:
        menu = window.fill_menu(name)
        return {menu.entrycget(i, "label").strip(): str(menu.entrycget(i, "state"))
                for i in range((menu.index("end") or 0) + 1) if menu.type(i) == "command"}

    floppies = entries("rx0")
    assert floppies["✓ BCPL compiler"] == "normal"
    assert floppies["Art gallery"] == "disabled"        # it is in the other drive
    assert floppies["4010 demonstration"] == "normal" and "Take it out" in floppies
    window.insert("rx0", "")
    assert "Take it out" not in entries("rx0") and "BCPL compiler" in entries("rx0")
    assert "✓ RT-11 V4" in entries("cartridge")


def test_a_4010_can_be_the_only_terminal(window: Desk) -> None:
    window.setup.console = "4010"
    window.flip("power")
    assert window.terminals is not None and window.terminals.second_terminal is None
    wait_for(window, lambda: window.running)
