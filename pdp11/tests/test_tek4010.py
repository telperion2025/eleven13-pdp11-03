# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""
The Tektronix 4010: what it stores and sends (graphics/tek4010.py), its line to the
emulator (serial_line.Line), and the demonstration disk.
"""

from __future__ import annotations

import sys
import time
import xml.etree.ElementTree as ElementTree
from collections.abc import Callable
from pathlib import Path

import pytest

from pdp11.graphics.tek4010 import (
    ALPHA,
    ERASE_TIME,
    GIN,
    GRAPH,
    HOME_Y,
    Character,
    Tek4010,
    Vector,
    glyph_runs,
    hard_copy,
)
from pdp11.serial_line import Line

REPOSITORY = Path(__file__).parents[2]
DEMO = REPOSITORY / "demos" / "tek4010"


@pytest.fixture
def sent() -> bytearray:
    return bytearray()


@pytest.fixture
def tube(sent: bytearray) -> Tek4010:
    return Tek4010(sent.extend)


def feed(tube: Tek4010, data: bytes) -> None:
    for byte in data:
        tube.feed(byte)


def address(x: int, y: int) -> bytes:
    return bytes([0o40 | y >> 5, 0o140 | y & 31, 0o40 | x >> 5, 0o100 | x & 31])


# -- alpha mode ----------------------------------------------------------------

def test_text_advances_and_lower_case_is_written_as_upper(tube: Tek4010) -> None:
    feed(tube, b"a B\r\n{")
    assert list(tube.stored) == [Character(0, HOME_Y, ord("A")), Character(28, HOME_Y, ord("B")),
                                 Character(0, HOME_Y - 22, ord("["))]


def test_characters_that_the_4010_does_not_write(tube: Tek4010) -> None:
    feed(tube, b"|}~\x7f\0")
    assert not tube.stored and tube.x == 0


def test_a_line_has_74_characters(tube: Tek4010) -> None:
    feed(tube, b"X" * 74)
    assert (tube.x, tube.y) == (0, HOME_Y - 22)


def test_second_column_and_full_page(tube: Tek4010) -> None:
    feed(tube, b"\r\n" * 34)
    assert (tube.y, tube.margin) == (19, 0)                 # the 35th line
    feed(tube, b"\r\n\r")
    assert (tube.x, tube.y, tube.margin, tube.page_full) == (512, HOME_Y, 1, False)
    feed(tube, b"\r\n" * 35)
    assert tube.page_full
    tube.page()
    assert (tube.x, tube.y, tube.margin, tube.page_full) == (0, HOME_Y, 0, False)


def test_erase_needs_escape_before_the_form_feed(tube: Tek4010) -> None:
    feed(tube, b"X\x0c")
    assert tube.stored
    tube.feed(0o33)
    assert tube.feed(0o14) == ERASE_TIME
    assert not tube.stored and (tube.x, tube.y) == (0, HOME_Y)


# -- graph mode ----------------------------------------------------------------

def test_the_square_with_diagonals_from_the_users_manual(tube: Tek4010) -> None:
    """Fig. 3-8: typed with the keys that the 4010 has, and leaving out what it may."""
    feed(tube, b"\x1d \x7f @" + b"7\x7f @" + b"7\x7f?_" + b" \x7f?_" + b" \x7f @" + b"7\x7f?_")
    assert list(tube.stored) == [
        Vector(0, 31, 0, 767), Vector(0, 767, 1023, 767), Vector(1023, 767, 1023, 31),
        Vector(1023, 31, 0, 31), Vector(0, 31, 1023, 767)]


def test_bytes_that_do_not_change_can_be_left_out(tube: Tek4010) -> None:
    feed(tube, b"\x1d" + address(100, 200))
    feed(tube, bytes([0o100 | 101 & 31]))                                    # low X
    feed(tube, bytes([0o140 | 201 & 31, 0o100 | 101 & 31]))                  # low Y
    feed(tube, bytes([0o140 | 201 & 31, 0o40 | 300 >> 5, 0o100 | 300 & 31])) # high X
    feed(tube, bytes([0o40 | 400 >> 5, 0o100 | 300 & 31]))                   # high Y
    high_y = 400 & ~31 | 201 & 31
    assert list(tube.stored) == [Vector(100, 200, 101, 200), Vector(101, 200, 101, 201),
                                 Vector(101, 201, 300, 201), Vector(300, 201, 300, high_y)]


def test_gs_moves_without_drawing_and_us_writes_where_the_beam_is(tube: Tek4010) -> None:
    feed(tube, b"\x1d" + address(10, 10) + b"\x1d" + address(500, 300) + b"\x1fA")
    assert list(tube.stored) == [Character(500, 300, ord("A"))]
    feed(tube, b"\x1d" + address(500, 300)[3:])             # the address is remembered
    assert (tube.x, tube.y) == (500, 300)


def test_cr_ends_graph_mode_at_the_margin(tube: Tek4010) -> None:
    feed(tube, b"\x1d" + address(500, 300) + b"\r")
    assert (tube.mode, tube.x, tube.y) == (ALPHA, 0, 300)


# -- reports to the computer ----------------------------------------------------

def test_a_key_sends_the_crosshair(tube: Tek4010, sent: bytearray) -> None:
    feed(tube, b"\x1b\x1a")
    assert tube.mode == GIN
    tube.move_crosshair(517, 2000)
    assert tube.cross_y == 779                              # the top of the screen
    tube.key(ord("K"))
    assert sent == bytes([ord("K"), 0o40 | 517 >> 5, 0o40 | 517 & 31, 0o40 | 779 >> 5,
                          0o40 | 779 & 31, 0o15])
    # The echo of that is not written, and its CR switches the characters on again.
    feed(tube, bytes(sent) + b"A")
    assert list(tube.stored) == [Character(0, HOME_Y, ord("A"))]


def test_enquiry(tube: Tek4010, sent: bytearray) -> None:
    feed(tube, b"\x1b\x05")
    assert sent == bytes([0o45, 0o40, 0o40, 0o40 | HOME_Y >> 5, 0o40 | HOME_Y & 31, 0o15])
    sent.clear()
    feed(tube, b"\x1d" + address(100, 200) + b"\x1b\x05")
    assert sent[0] == 0o51 and tube.mode == GRAPH
    sent.clear()
    tube.move_crosshair(3, 4)
    feed(tube, b"\x1b\x1a\x1b\x05")
    assert sent == b"\x20\x23\x20\x24\r" and tube.mode == ALPHA


# -- pictures --------------------------------------------------------------------

def test_font_has_a_shape_for_every_character() -> None:
    shapes = {tuple(glyph_runs(code)) for code in range(0o41, 0o140)}
    assert len(shapes) == 63 and () not in shapes
    assert glyph_runs(ord("L")) == [(0, 0, 4), *((row, 0, 0) for row in range(1, 7))]


def test_hard_copy_is_svg(tube: Tek4010) -> None:
    feed(tube, b"<\x1d" + address(0, 0) + address(1023, 779))
    picture = ElementTree.fromstring(hard_copy(list(tube.stored)))
    paths = picture.findall(".//{http://www.w3.org/2000/svg}path")
    assert paths[0].get("d") == "M0 780L1023 1" and paths[1].get("d")


# -- the line, and --console raw ---------------------------------------------------

def wait_for(condition: Callable[[], bool], seconds: float = 30.0) -> None:
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.005)


def test_the_line_passes_every_character_both_ways() -> None:
    data = bytes(range(128))
    echo = "import os\nn = 0\nwhile n < 128:\n b = os.read(0, 256); n += len(b); os.write(1, b)"
    line = Line([sys.executable, "-c", echo])
    received = bytearray()
    line.send(data)

    def finished() -> bool:
        received.extend(line.receive(50))
        return not line.open

    wait_for(finished)
    assert received == data
    line.close()
    assert line.wait() == 0


def test_demonstration_disk_holds_the_source() -> None:
    """RX01 sectors are interleaved, so look at the parts that lie together."""
    disk = (DEMO / "tekdem.rx01").read_bytes()
    source = (DEMO / "TEKDEM.MAC").read_bytes().replace(b"\n", b"\r\n")
    missing = [i for i in range(0, len(source) - 127, 128) if source[i:i + 128] not in disk]
    assert not missing
