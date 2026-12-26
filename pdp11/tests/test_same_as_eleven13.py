"""
Comparison with eleven13, the repository that this one was cut out of.

Random machine states, disk controller programs and whole boots of RT-11 are run on both
emulators, and then their states must be equal: registers, memory, devices and the clock's
event queue. The seed is fixed, so a failure repeats.

It needs a checkout of eleven13 whose name is in ELEVEN13, with its test tools built, and
those of this repository (`make -C pascal test-tools` in both). CI does that, with the
version that this repository was last brought up to. Otherwise the tests are skipped.
"""

from __future__ import annotations

import base64
import filecmp
import json
import os
import random
import subprocess
import zlib
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from pdp11.disks import RT11_FLOPPY, RT11_PACK

ROOT = Path(__file__).parents[2]
OURS = ROOT / "pascal" / "build" / "lockstep"
MASTER = Path(os.environ.get("ELEVEN13", ROOT.parent / "eleven13"))
THEIRS = MASTER / "pascal" / "build" / "lockstep"
pytestmark = pytest.mark.skipif(not (OURS.exists() and THEIRS.exists()),
                                reason="there is no eleven13 to compare with")

SEED = 1103
CASES = int(os.environ.get("CASES", "3000"))
RAM_WORDS = 0o10000
RAM_BYTES = 2 * RAM_WORDS
STEPS = 4
WORD = 0o177777
State = dict[str, Any]

# What an 11/03 in eleven13 has too, because larger PDP-11s need it
ONLY_THEIRS = {".cpu." + name for name in (
    "banked", "sps", "other_set", "cpu_error", "stack_limit", "pirq", "register_changes",
    "instruction_pc")} | {".profile", ".mmu", ".map", ".rom.base"}


class Emulator:
    """A process that takes a state and gives one back"""

    def __init__(self, program: Path, arguments: list[str]) -> None:
        self._process = subprocess.Popen([program, *arguments], stdin=subprocess.PIPE,
                                         stdout=subprocess.PIPE, text=True)

    def run(self, state: State, steps: int) -> State:
        assert self._process.stdin is not None and self._process.stdout is not None
        self._process.stdin.write(f"{steps} {json.dumps(state)}\n")
        self._process.stdin.flush()
        answer = self._process.stdout.readline()
        assert answer, "the emulator has crashed"
        result: State = json.loads(answer)
        return result

    def close(self) -> None:
        self._process.communicate()


class Both:
    """The two emulators, with copies of the same disks"""

    def __init__(self, directory: Path, disks: dict[str, bytes],
                 memory: int = RAM_WORDS) -> None:
        self.directories = directory / "ours", directory / "theirs"
        ours: list[str] = []
        theirs: list[str] = []
        for name, content in disks.items():
            for folder, arguments, option in (
                    (self.directories[0], ours, "--" + name),
                    (self.directories[1], theirs, "--disk" if name == "rx" else "--" + name)):
                folder.mkdir(exist_ok=True)
                (folder / name).write_bytes(content)
                arguments += [option, str(folder / name)]
        # The same boot PROM, and only the devices that are here too
        rom, config = directory / "rom", directory / "devices.json"
        rom.write_bytes(random.Random(SEED).randbytes(1024))
        config.write_text('{"devices": ["dl11_console", "kw11l", "rx11", "rk11_rk05"]}')
        common = ["--memory", f"{memory:o}", "--bootrom", str(rom)]
        theirs += ["--machine", "11/03", "--config", str(config), *common]
        self._ours = Emulator(OURS, [*common, *ours])
        self._theirs = Emulator(THEIRS, theirs)
        self.fresh = fresh_state(directory / "snapshot", theirs)

    def run(self, state: State, steps: int) -> tuple[State, list[str]]:
        """The state afterwards, and the differences"""
        ours, theirs = self._ours.run(state, steps), self._theirs.run(state, steps)
        return theirs, [line for line in differences(readable(ours), readable(theirs))
                        if "_path" not in line]

    def close(self) -> None:
        self._ours.close()
        self._theirs.close()


def fresh_state(snapshot: Path, arguments: list[str]) -> State:
    """eleven13's state when the power has just come on"""
    subprocess.run([THEIRS.with_name("eleven13"), *arguments, "--save", snapshot], input=b"\5Q\n",
                   check=True, capture_output=True, timeout=60)
    core = json.loads(snapshot.read_text())["core"]
    state: State = json.loads(zlib.decompress(base64.b64decode(core)))
    return state


def words_of(memory: State) -> list[int]:
    data = zlib.decompress(base64.b64decode(memory["data"]))
    return list(memoryview(data).cast("H"))


def packed(words: list[int]) -> State:
    data = b"".join(word.to_bytes(2, "little") for word in words)
    return {"words": len(words), "data": base64.b64encode(zlib.compress(data, 1)).decode()}


def readable(state: State) -> State:
    """The state with memory as a list of words"""
    return {**state, "ram": words_of(state["ram"]), "rom": words_of(state["rom"])}


def differences(ours: Any, theirs: Any, path: str = "") -> Iterator[str]:
    if isinstance(ours, dict) and isinstance(theirs, dict):
        for key in sorted(ours.keys() | theirs.keys()):
            name = f"{path}.{key}"
            if name not in ONLY_THEIRS:
                yield from differences(ours.get(key, "nothing"), theirs.get(key, "nothing"), name)
    elif isinstance(ours, list) and isinstance(theirs, list) and len(ours) == len(theirs):
        if ours != theirs:
            for i, (left, right) in enumerate(zip(ours, theirs, strict=True)):
                yield from differences(left, right, f"{path}[{i:o}]")
    elif ours != theirs:
        kind = "o" if isinstance(ours, int) and isinstance(theirs, int) else ""
        yield f"{path}: {ours:{kind}} here, {theirs:{kind}} there"


# -- instructions ------------------------------------------------------------------------

DEVICE_REGISTERS = (0o177400, 0o177170, 0o177560, 0o177546, 0o173000)


def random_opcode(rng: random.Random) -> int:
    kind = rng.randrange(18)
    if kind < 6:                                              # two operands
        return rng.choice([1, 2, 3, 4, 5, 6, 9, 10, 11, 12, 13, 14]) << 12 | rng.randrange(4096)
    if kind < 10:                                             # one operand, MTPS, MFPS, MARK
        return rng.choice([0, 0o100000]) | rng.randrange(0o5000, 0o7000)
    if kind == 10:                                            # branches
        return rng.choice([0, 0o100000]) | rng.randrange(0o400, 0o4000)
    if kind == 11:                                            # JMP to SWAB, JSR
        return rng.choice([rng.randrange(0o100, 0o400), 0o4000 | rng.randrange(0o1000)])
    if kind == 12:
        return rng.choice([rng.randrange(0o10), 0o104000 | rng.randrange(0o1000)])
    if kind < 15:                                             # EIS, SOB
        return 0o070000 | rng.randrange(0o10000)
    if kind == 15:                                            # FIS
        return 0o075000 | rng.randrange(0o50)
    return rng.randrange(0o200000)


def random_address(rng: random.Random) -> int:
    kind = rng.randrange(40)
    if kind == 0:
        return rng.randrange(0o200000)
    if kind == 1:
        return rng.choice(DEVICE_REGISTERS) + 2 * rng.randrange(8) & WORD
    if kind == 2:
        return rng.randrange(0o1000)
    if kind == 3:
        return rng.randrange(RAM_BYTES)
    return rng.randrange(0o1000, RAM_BYTES - 0o100) & ~1


def random_psw(rng: random.Random) -> int:
    psw = rng.randrange(16) | rng.choice([0, 0, 0o340, rng.randrange(8) << 5])
    return psw | 0o20 if rng.randrange(20) == 0 else psw


def test_instructions(tmp_path: Path) -> None:
    rng = random.Random(SEED)
    both = Both(tmp_path, {"rx": bytes(256256)})
    failures = []
    for case in range(CASES):
        ram = [rng.randrange(0o200000) for _ in range(RAM_WORDS)]
        for vector in range(0, 0o200, 2):                     # handlers in memory
            ram[vector] = rng.randrange(0o1000, RAM_BYTES) & ~1
            ram[vector + 1] = random_psw(rng) & ~0o20
        for i in range(0o400, RAM_WORDS, 3):                  # pointers for the indirect modes
            ram[i] = random_address(rng)
        start = rng.randrange(0o1000, RAM_BYTES - 0o200) & ~1
        for i in range(24):
            ram[start // 2 + i] = random_opcode(rng) if i % 3 != 2 else random_address(rng)
        cpu = {**both.fresh["cpu"], "psw": random_psw(rng), "halted": False, "waiting": False,
               "trap_requests": 0,
               "R": [*(random_address(rng) for _ in range(6)), random_address(rng) & ~1, start]}
        state = {**both.fresh, "cpu": cpu, "ram": packed(ram)}
        _, found = both.run(state, STEPS)
        if found:
            code = " ".join(f"{word:06o}" for word in ram[start // 2:start // 2 + 6])
            failures.append(f"case {case}, code {code}: " + "; ".join(found[:6]))
            if len(failures) == 10:
                break
    both.close()
    assert not failures, "\n".join(failures)


# -- disk controllers -----------------------------------------------------------------------

CONTROLLERS = {"rx": (0o177170, 2), "rk": (0o177400, 8), "rl": (0o174400, 5)}
SIZES = {"rx": 77 * 26 * 128, "rk": 203 * 2 * 12 * 512, "rl": 512 * 2 * 40 * 256}
RTI_HANDLER, BUFFER = 0o700, 0o4000


def controller_program(rng: random.Random, base: int, count: int) -> list[int]:
    """Write to a controller's registers as a driver might, start it, and count."""
    code: list[int] = []
    for _ in range(rng.randrange(3, 12)):
        register = base + 2 * rng.randrange(count)
        value = rng.choice([
            rng.randrange(0o100), rng.randrange(0o100) | 1, rng.randrange(0o200) | 0o101,
            -rng.randrange(1, 600) & WORD, rng.randrange(BUFFER, RAM_BYTES // 2) & ~1,
            rng.randrange(0o200000), rng.randrange(16) << 8 | rng.randrange(0o40), 0o40, 0])
        if rng.randrange(8) == 0:
            code += [0o105737, register + rng.randrange(2)]             # TSTB @#register
        elif rng.randrange(12) == 0:
            code += [0o112737, value, register + rng.randrange(2)]      # MOVB #value,@#register
        elif rng.randrange(6) == 0:
            code += [0o013704, register]                                # MOV @#register,R4
        else:
            code += [0o012737, value, register]                         # MOV #value,@#register
    return [*code, 0o005200, 0o000776]                                  # INC R0, BR .-2


@pytest.mark.parametrize("name", CONTROLLERS)
def test_disk_controllers(tmp_path: Path, name: str) -> None:
    rng = random.Random(f"{SEED} {name}")
    content = rng.randbytes(min(SIZES[name], 300_000)).ljust(SIZES[name], b"\0")
    both = Both(tmp_path, {name: content})
    state = both.fresh
    for case in range(CASES // 4):
        if rng.randrange(4) == 0:               # otherwise go on from where the last one ended
            state = both.fresh
        ram = words_of(state["ram"])
        ram[:0o200] = [RTI_HANDLER, 0o340] * 0o100
        ram[RTI_HANDLER // 2] = 2
        program = controller_program(rng, *CONTROLLERS[name])
        ram[0o400:0o400 + len(program)] = program
        ram[BUFFER // 2:BUFFER // 2 + 16] = [rng.randrange(0o200000) for _ in range(16)]
        registers = [*state["cpu"]["R"][:6], 0o600, 0o1000]
        cpu = {**state["cpu"], "R": registers, "psw": rng.choice([0, 0o340]), "halted": False,
               "waiting": False, "trap_requests": 0}
        steps = rng.choice([20, 100, 400, 4000])
        state, found = both.run({**state, "cpu": cpu, "ram": packed(ram)}, steps)
        words = " ".join(f"{word:o}" for word in program)
        assert not found, f"case {case}, {steps} steps, code {words}: " + "; ".join(found[:8])
    both.close()
    ours, theirs = both.directories
    assert filecmp.cmp(ours / name, theirs / name, shallow=False)


# -- RT-11 -------------------------------------------------------------------------------------

@pytest.mark.parametrize(("name", "disk", "register"), [("rx", RT11_FLOPPY, 0o177170),
                                                        ("rk", RT11_PACK, 0o177412)])
def test_the_same_boot(tmp_path: Path, name: str, disk: Path, register: int) -> None:
    """The devices do the same things at the same bus cycles."""
    content = disk.read_bytes()
    both = Both(tmp_path, {name: content}, 0o70000)
    block = content[26 * 128:27 * 128] if name == "rx" else content[:512]
    ram = list(memoryview(block).cast("H"))
    cpu = {**both.fresh["cpu"], "R": [0, register, 0, 0, 0, 0, 0o2000, 0], "psw": 0,
           "halted": False, "waiting": False, "trap_requests": 0}
    state = {**both.fresh, "cpu": cpu, "ram": packed(ram + [0] * (0o70000 - len(ram)))}
    for part in range(60):
        state, found = both.run(state, 50_000)
        assert not found, f"part {part}: " + "; ".join(found[:10])
    assert "RT-11" in subprocess.run(["strings"], input=b"".join(
        word.to_bytes(2, "little") for word in words_of(state["ram"])), capture_output=True,
        check=True).stdout.decode()
    both.close()
    ours, theirs = both.directories
    assert (ours / name).read_bytes() == (theirs / name).read_bytes()
