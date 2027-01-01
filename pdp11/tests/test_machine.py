# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""The machine with its own software: RT-11, the floppies in the box, and the front panel"""

from __future__ import annotations

import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from pdp11 import disks
from pdp11.graphics.tek4010 import GIN, Vector
from pdp11.tests.rt11 import Machine, copy_of


def time_used(machine: Machine) -> float:
    """by the emulator, in seconds"""
    found = subprocess.run(["ps", "-o", "time=", "-p", str(machine.console.process.pid)],
                           capture_output=True, text=True, check=True).stdout
    seconds = 0.0
    for part in found.strip().replace("-", ":").split(":"):
        seconds = 60 * seconds + float(part)
    return seconds


@pytest.fixture
def pack(tmp_path: Path) -> str:
    return f"--rk={copy_of('rt11-v4.rk05', tmp_path)}"


def test_rt11_knows_the_machine(pack: str) -> None:
    with Machine(pack) as machine:
        machine.boot()
        config = machine.command("SHOW CONFIG")
        assert "LSI" in config and "EIS" in config and "FIS" in config
        assert "60 cycle" in config.replace("Cycle", "cycle")
        assert machine.off() == 0


def test_rt11_starts_from_a_floppy(tmp_path: Path) -> None:
    with Machine(f"--rx={copy_of('rt11-v4.rx01', tmp_path)}") as machine:
        machine.boot()
        assert "PIP" in machine.command("DIR")


def test_bcpl(pack: str, tmp_path: Path) -> None:
    with Machine(pack, f"--rx={copy_of('bcpl.rx01', tmp_path)}") as machine:
        machine.boot()
        machine.command("RUN DX0:BCPL DX0:HELLO")
        assert "ello" in machine.command("RUN DX0:HELLO")
        machine.command("RUN DX0:SURF")
        machine.run(1)
        assert sum(isinstance(mark, Vector) for mark in machine.tube.stored) > 100


def test_fortran(pack: str, tmp_path: Path) -> None:
    """Install it as its manual says. Then compile, link and run programs, and compare what
    they write with what they write in eleven13."""
    sources, floppy = Path(__file__).parent / "fortran", tmp_path / "work.rx01"
    tool = [sys.executable, "-I", str(disks.ROOT / "bcpl" / "rt11disk.py")]
    subprocess.run([*tool, "new", floppy], check=True)
    for name in ("LANG", "FORMS", "ERRORS"):
        subprocess.run([*tool, "put", floppy, sources / f"{name}.FOR"], check=True)
    with Machine(pack, f"--rx={copy_of('fortran.rx01', tmp_path)}", f"--rx={floppy}") as machine:
        machine.boot()
        machine.command("COPY DX0:(FORTRA.SAV,FORLIB.OBJ) SY:")
        answers = ["12,2.5", "  7   1500", "3,,2*7 5", "'XY'", "FORTRAN IV"]
        for name, typed in (("LANG", []), ("FORMS", answers)):
            assert "?" not in machine.command(f"FORTRAN DX1:{name}")
            assert "?" not in machine.command(f"LINK {name},FORLIB")
            wanted = (sources / f"{name}.TXT").read_text().strip()
            written = machine.command("\r".join([f"RUN {name}", *typed]), "\r\n\r\n.")
            written = written.replace("\r", "").split("\n", 1)[1][:-1]
            assert written.strip() == wanted
        errors = machine.command("FORTRAN DX1:ERRORS").replace("\r", "")
        assert (sources / "ERRORS.TXT").read_text().strip() in errors
        machine.command("EXECUTE DX0:WAVE/LINKLIBRARY:FORLIB")
        machine.run(1)
        assert sum(isinstance(mark, Vector) for mark in machine.tube.stored) > 300


def test_the_gallery(pack: str, tmp_path: Path) -> None:
    with Machine(pack, f"--rx={copy_of('gallery.rx01', tmp_path)}") as machine:
        machine.boot()
        machine.command("RUN DX0:ART", "Picture? ")
        for picture in "123":
            machine.tube.stored.clear()
            machine.command(picture, "Picture? ")
            machine.run(0.5)
            assert sum(isinstance(mark, Vector) for mark in machine.tube.stored) > 100, picture
        machine.command("Q")


def test_the_4010_demonstration(pack: str, tmp_path: Path) -> None:
    with Machine(pack, f"--rx={copy_of('tekdem.rx01', tmp_path)}") as machine:
        machine.boot()
        machine.console.send(b"RUN DX0:TEKDEM\r")

        def wait_for_mode(mode: str) -> None:
            end = time.monotonic() + 30
            while machine.tube.mode != mode:
                assert time.monotonic() < end
                machine.run(0.01)

        machine.run(1)
        machine.tube.key(ord("4"))              # draw with the crosshair
        for x, y in ((200, 200), (400, 500), (1023, 31)):
            wait_for_mode(GIN)
            machine.tube.move_crosshair(x, y)
            machine.tube.key(ord(" "))
            machine.run(0.1)
        wait_for_mode(GIN)
        assert [mark for mark in machine.tube.stored if isinstance(mark, Vector)] == [
            Vector(200, 200, 200, 200), Vector(200, 200, 400, 500), Vector(400, 500, 1023, 31)]


def test_floppies_are_changed_while_it_runs(pack: str, tmp_path: Path) -> None:
    bcpl, gallery = copy_of("bcpl.rx01", tmp_path), copy_of("gallery.rx01", tmp_path)
    with Machine(pack, f"--rx={bcpl}") as machine:
        machine.boot()
        assert "BCPL" in machine.command("DIR DX0:")
        machine.tell(f"RX0 {gallery}")
        assert "ART" in machine.command("DIR DX0:")
        machine.tell(f"RX1 {bcpl}")
        assert "BCPL" in machine.command("DIR DX1:")
        machine.tell("RX0")
        assert "?DIR-F-" in machine.command("DIR DX0:")
        (tmp_path / "large").write_bytes(bytes(disks.RK05_BYTES))
        machine.tell(f"RX0 {tmp_path / 'large'}")
        machine.tell(f"RX0 {tmp_path / 'missing'}")
        assert machine.panel_text.count("ERROR") == 2 and "RX1" in machine.panel_text
        assert not (tmp_path / "missing").exists()


def test_a_blank_floppy(pack: str, tmp_path: Path) -> None:
    blank = tmp_path / "blank.rx01"
    disks.make_blank(str(blank), disks.RX01_BYTES)
    with Machine(pack) as machine:
        machine.boot()
        machine.tell(f"RX0 {blank}")
        machine.command("INITIALIZE DX0:", "Are you sure? ")
        machine.command("Y")
        machine.command("COPY SY:V4USER.TXT DX0:")
        assert "Welcome" in machine.command("TYPE DX0:V4USER.TXT")
    assert b"Welcome" in blank.read_bytes()


def test_the_halt_switch(pack: str) -> None:
    with Machine(pack) as machine:
        machine.boot()
        machine.tell("HALT 1")
        first = machine.until("@")
        assert machine.panel_text.endswith("RUN 0\n")
        machine.console.send(b"P\r")
        assert machine.until("@") != first          # one instruction further
        machine.tell("HALT 0")
        machine.console.send(b"P\r")
        machine.run(0.2)
        assert machine.panel_text.endswith("RUN 1\n")
        assert "SWAP" in machine.command("DIR SY:SWAP.SYS")


def test_it_can_be_switched_on_with_the_switch_on_halt(pack: str) -> None:
    with Machine(pack) as machine:
        machine.panel.send(b"HALT 1\n")
        machine.until("@")
        machine.tell("HALT 0")
        machine.console.send(b"P\r")
        machine.run(1)
        machine.command("", "\n.")


def test_the_clock_switch(pack: str) -> None:
    def seconds() -> int:
        found = machine.command("TIME").split("\n")[1].strip()
        hours, minutes, rest = found.split(":")
        return int(hours) * 3600 + int(minutes) * 60 + int(rest)

    with Machine(pack, "--throttle") as machine:
        machine.boot()
        machine.tell("LTC 0")
        start = seconds()
        machine.run(1.5)
        assert seconds() == start
        machine.tell("LTC 1")
        machine.run(3)
        assert start + 2 <= seconds() <= start + 6


def test_the_clock_is_right_while_rt11_waits(pack: str) -> None:
    """Without --throttle. The computer has nothing to do then either."""
    with Machine(pack) as machine:
        machine.boot()
        machine.command("TIME 12:00:00")
        used = time_used(machine)
        machine.run(4)
        assert time_used(machine) - used < 1
        found = machine.command("TIME").split()[1]
        assert "12:00:03" <= found <= "12:00:06"


def test_a_snapshot_goes_on_where_it_was(pack: str, tmp_path: Path) -> None:
    snapshot = tmp_path / "snapshot"
    with Machine(pack, f"--save={snapshot}") as machine:
        machine.boot()
        machine.command("DATE 1-JUN-75")
        assert machine.off() == 0
    with Machine(pack, f"--restore={snapshot}") as machine:
        machine.until("@")                          # it was halted to be saved
        machine.command("P", "\n")
        assert "1-Jun-75" in machine.command("DATE")


def test_the_signal_that_macos_sends_when_a_terminal_closes(pack: str, tmp_path: Path) -> None:
    snapshot = tmp_path / "snapshot"
    with Machine(pack, f"--save={snapshot}") as machine:
        machine.boot()
        machine.console.process.send_signal(signal.SIGHUP)
        assert machine.off() == 0 and snapshot.exists()


def test_without_a_disk_it_is_in_the_monitor() -> None:
    with Machine() as machine:
        machine.until("@")
        machine.console.send(b"1000/\r")
        machine.until("000000")
