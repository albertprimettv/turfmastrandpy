#!/usr/bin/env python3
"""Neo Turf Masters randomizer: Python port of turfmastrand.c.

    ./turfmastrand.py --p1 200-p1.p1 --out out.p1 [--seed HEX] [--holes] [--pins]

A single file that needs only the Python 3.9+ standard library. It includes a
port of the PCG32 generator from pcg_basic.c; see the notice above that section.
"""

import ctypes
import ctypes.util
import hashlib
import math
import re
import struct
import sys
import time
from typing import Callable, List, Optional, Sequence, Tuple

# ---------------------------------------------------------------------------
# PCG32 random number generation: port of pcg_basic.c from pcg-c-basic-0.9.
#
# Copyright 2014 Melissa O'Neill <oneill@pcg-random.org>
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
# For additional information about the PCG random number generation scheme,
# including its license and other licensing options, visit
#
#     http://www.pcg-random.org
# ---------------------------------------------------------------------------

_MASK32 = 0xFFFFFFFF
_MASK64 = 0xFFFFFFFFFFFFFFFF
_MULTIPLIER = 6364136223846793005

# The two halves of PCG32_INITIALIZER.
DEFAULT_STATE = 0x853C49E6748FEA9B
DEFAULT_INC = 0xDA3E39CB94B95BDB


class Pcg32:
    def __init__(self) -> None:
        self.state = DEFAULT_STATE
        self.inc = DEFAULT_INC

    def srandom(self, initstate: int, initseq: int) -> None:
        """Seed with a state initializer and a sequence selection constant."""
        self.state = 0
        self.inc = ((initseq << 1) | 1) & _MASK64
        self.random()
        self.state = (self.state + initstate) & _MASK64
        self.random()

    def random(self) -> int:
        """Return a uniformly distributed 32-bit random number."""
        oldstate = self.state
        self.state = (oldstate * _MULTIPLIER + self.inc) & _MASK64
        xorshifted = (((oldstate >> 18) ^ oldstate) >> 27) & _MASK32
        rot = oldstate >> 59
        return ((xorshifted >> rot) | (xorshifted << (-rot & 31))) & _MASK32

    def boundedrand(self, bound: int) -> int:
        """Return a uniformly distributed number r, where 0 <= r < bound."""
        threshold = (0x100000000 - bound) % bound
        while True:
            r = self.random()
            if r >= threshold:
                return r % bound


# ---------------------------------------------------------------------------
# Randomizer
# ---------------------------------------------------------------------------

VERSION_MAJOR = 0
VERSION_MINOR = 1

EXPECTED_SHA1 = "e7ef87e1de21d2bb17ef17bb08657e92363f0e9a"

HOLES_PER_COURSE = 18
COURSE_COUNT = 4
HOLE_COUNT = HOLES_PER_COURSE * COURSE_COUNT

# Per-course hole info tables, in course order.
HOLE_INFO_OFFSETS = (0x157B6C, 0x157EFC, 0x1580C4, 0x157D34)
HOLE_INFO_STRIDE = 24

MASK32 = 0xFFFFFFFF


def f32(value: float) -> float:
    """Round to single precision, as storing to a C float does."""
    return struct.unpack("<f", struct.pack("<f", value))[0]


def load_float_trig() -> Tuple[Callable[[float], float], Callable[[float], float]]:
    """Return the C library's cosf and sinf.

    Rounding math.cos/math.sin to single precision isn't equivalent: the last bit
    sometimes differs, which moves a pin by one pixel for a few seeds in 100,000.
    """
    try:
        name = "ucrtbase" if sys.platform == "win32" else ctypes.util.find_library("m")
        libm = ctypes.CDLL(name)
        functions = (libm.cosf, libm.sinf)
    except (OSError, AttributeError):
        # 32-bit Windows has no cosf/sinf; its C headers define them this way.
        return (lambda x: f32(math.cos(x))), (lambda x: f32(math.sin(x)))
    for function in functions:
        function.argtypes = [ctypes.c_float]
        function.restype = ctypes.c_float
    return functions


cosf, sinf = load_float_trig()

TWO_PI = f32(6.283185307179586476925286766559)


def read16(data: bytearray, offset: int) -> int:
    return struct.unpack_from(">H", data, offset)[0]


def read32(data: bytearray, offset: int) -> int:
    return struct.unpack_from(">I", data, offset)[0]


def write16(data: bytearray, offset: int, value: int) -> None:
    struct.pack_into(">H", data, offset, value)


def write32(data: bytearray, offset: int, value: int) -> None:
    struct.pack_into(">I", data, offset, value)


def read_pointer(data: bytearray, offset: int) -> int:
    """Read a 68000 address and convert it to an offset in the p1 file."""
    return 0x100000 ^ read32(data, offset)


def rand_float(rng: Pcg32) -> float:
    # The C code converts to float before dividing, so this can return 1.0.
    return f32(rng.random()) / 4294967296.0


def shuffle(old_to_new: Sequence[int], data: bytearray, offsets: Sequence[int],
            size: int, stride: int) -> None:
    """Move each hole's `size`-byte record to its new position."""
    length = HOLES_PER_COURSE * stride
    buffers = [bytes(data[offset:offset + length]) for offset in offsets]
    for old_index, new_index in enumerate(old_to_new):
        new_course, new_hole = divmod(new_index, HOLES_PER_COURSE)
        old_course, old_hole = divmod(old_index, HOLES_PER_COURSE)
        dst = offsets[new_course] + new_hole * stride
        src = old_hole * stride
        data[dst:dst + size] = buffers[old_course][src:src + size]


def reindex16(old_to_new: Sequence[int], data: bytearray, offset: int, stride: int,
              terminator: int, count: Optional[int] = None) -> None:
    """Remap (course << 8 | hole) entries. `stride` is in 16-bit units."""
    i = 0
    while count is None or i < count:
        course_hole = read16(data, offset)
        if course_hole == terminator:
            break
        index = (course_hole >> 8) * HOLES_PER_COURSE + (course_hole & 0xFF) - 1
        course, hole = divmod(old_to_new[index], HOLES_PER_COURSE)
        write16(data, offset, (course << 8) | (hole + 1))
        offset += stride * 2
        i += 1


def reindex32(old_to_new: Sequence[int], data: bytearray, offset: int, stride: int,
              terminator: int, count: Optional[int] = None) -> None:
    """Remap (course << 16 | hole) entries. `stride` is in 32-bit units."""
    i = 0
    while count is None or i < count:
        course_hole = read32(data, offset)
        if course_hole == terminator:
            break
        index = (course_hole >> 16) * HOLES_PER_COURSE + (course_hole & 0xFFFF) - 1
        course, hole = divmod(old_to_new[index], HOLES_PER_COURSE)
        write32(data, offset, (course << 16) | (hole + 1))
        offset += stride * 4
        i += 1


def randomize_pins(rng: Pcg32, data: bytearray, hole_info_offset: int) -> None:
    for hole in range(HOLES_PER_COURSE):
        hole_data = read_pointer(data, hole_info_offset + hole * HOLE_INFO_STRIDE)
        pins = read_pointer(data, hole_data + 2)
        objects = read_pointer(data, hole_data + 6)
        # Object type 0 is the green.
        while read16(data, objects) != 0xFFFF:
            if read16(data, objects) >> 8 == 0x00:
                break
            objects += 6
        green_x = read16(data, objects + 2)
        green_y = read16(data, objects + 4)
        for pin in range(pins, pins + 8 * 4, 4):
            # Every step is rounded to single precision to match the C floats.
            # The order of the two rand_float calls matters.
            radius = f32(64.0 * f32(math.sqrt(rand_float(rng))))
            theta = f32(rand_float(rng) * TWO_PI)
            local_x = f32(radius * cosf(theta))
            local_y = f32(radius * sinf(theta))
            # int() truncates toward zero, like the C cast.
            write16(data, pin, (green_x + int(f32(local_x + 0.5))) & 0xFFFF)
            write16(data, pin + 2, (green_y + int(f32(local_y + 0.5))) & 0xFFFF)


def patch_trees(data: bytearray, hole_info_offset: int, expected_tree_type: int) -> None:
    for hole in range(HOLES_PER_COURSE):
        hole_data = read_pointer(data, hole_info_offset + hole * HOLE_INFO_STRIDE)
        objects = read_pointer(data, hole_data + 6)
        while True:
            type_flags = read16(data, objects)
            if type_flags == 0xFFFF:
                break
            if type_flags >> 8 in (0x4, 0x5, 0xA):
                write16(data, objects, (expected_tree_type << 8) | (type_flags & 0xFF))
            objects += 6


def byteswap(data: bytearray) -> None:
    """Swap the bytes of every 16-bit word in place."""
    end = len(data) & ~1
    data[0:end:2], data[1:end:2] = data[1:end:2], data[0:end:2]


def randomize_holes(rng: Pcg32, data: bytearray) -> None:
    old_to_new = list(range(HOLE_COUNT))
    for i in range(HOLE_COUNT - 1):
        # Plain modulo, not boundedrand: this is what the C code does.
        j = i + rng.random() % (HOLE_COUNT - i)
        old_to_new[i], old_to_new[j] = old_to_new[j], old_to_new[i]

    # hole data
    shuffle(old_to_new, data, HOLE_INFO_OFFSETS, 24, HOLE_INFO_STRIDE)
    # preview audio cues
    shuffle(old_to_new, data, (0x17A280 + 2, 0x17A2EC + 2, 0x17A358 + 2, 0x17A3C4 + 2), 4, 6)
    # preview graphic pointers
    shuffle(old_to_new, data, (0x17A74C, 0x17A794, 0x17A7DC, 0x17A824), 4, 4)
    # preview yard ranges
    shuffle(old_to_new, data, (0x17A9E0, 0x17AA16, 0x17AA4C, 0x17AA82), 3, 3)

    # holes using alternate wind meter hud location
    reindex16(old_to_new, data, 0x155622, 1, 0x0000)
    # holes with cliff face sprites
    reindex16(old_to_new, data, 0x1614E4, 5, 0xFFFF)
    # holes that play $104E audio cue (waterfall splash) at hole start
    reindex16(old_to_new, data, 0x161522, 1, 0xFFFF)
    # holes with animating water planes
    reindex16(old_to_new, data, 0x161C18, 4, 0x0000, 2)
    # preview topdown x-coord
    reindex16(old_to_new, data, 0x17A86C, 2, 0xFFFF)
    # demo holes
    reindex32(old_to_new, data, 0x10F2EA, 1, 0x00000000, 5)
    # holes with cliffs
    reindex32(old_to_new, data, 0x15A1DC, 2, 0xFFFFFFFF)

    for offset, tree_type in zip(HOLE_INFO_OFFSETS, (0xA, 0x5, 0x5, 0x4)):
        patch_trees(data, offset, tree_type)


def randomize(data: bytearray, seed: int, holes: bool, pins: bool) -> None:
    """Apply the randomizer in place to a verified p1 image."""
    rng = Pcg32()
    byteswap(data)

    # The seed is a uint32_t in C, so these additions wrap at 32 bits.
    if holes:
        rng.srandom((seed + 0x100000) & MASK32, DEFAULT_INC)
        randomize_holes(rng, data)
    if pins:
        rng.srandom((seed + 0x200000) & MASK32, DEFAULT_INC)
        for offset in HOLE_INFO_OFFSETS:
            randomize_pins(rng, data, offset)

    # patch the title screen banner with randomizer info
    banner = b"TurfMastRand V%d.%d Seed %08X\xFE" % (VERSION_MAJOR, VERSION_MINOR, seed)
    data[0xFFFC0:0xFFFC0 + len(banner)] = banner
    write32(data, 0x17EEDE, 0x2FFFC0)
    write16(data, 0x17EEE6, 0x7097)
    write32(data, 0x17EECE, 0x2FFFC0)
    write16(data, 0x17EECA, 0x7097)

    byteswap(data)

    # place a human readable watermark in the rom
    watermark = b"TurfMastRandV%d.%dSeed%08XGLHF" % (VERSION_MAJOR, VERSION_MINOR, seed)
    data[0xFFFE0:0xFFFE0 + len(watermark)] = watermark


def parse_seed(text: str) -> Optional[int]:
    """Parse like sscanf("%x") into a uint32_t; None if there is no number.

    Leading whitespace, a sign and a 0x prefix are accepted, and trailing
    garbage is ignored. A bare "0x" is not a number. Values are parsed as 64-bit (saturating), then truncated.
    """
    match = re.match(r"[ \t\n\v\f\r]*([+-]?)(?:0[xX]|(?!0[xX]))([0-9a-fA-F]+)", text)
    if not match:
        return None
    value = int(match.group(2), 16)
    if value > 0xFFFFFFFFFFFFFFFF:
        value = 0xFFFFFFFFFFFFFFFF
    elif match.group(1) == "-":
        value = -value
    return value & MASK32


def default_seed() -> int:
    rng = Pcg32()
    rng.srandom(int(time.time()), DEFAULT_INC)
    return rng.random()


def main(argv: List[str]) -> int:
    # Let file names that aren't valid in the current encoding print unchanged.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="surrogateescape")

    seed = default_seed()
    p1_filename = None
    out_filename = None
    holes = False
    pins = False

    args = iter(argv[1:])
    for arg in args:
        if arg == "--p1":
            p1_filename = next(args, None)
        elif arg == "--out":
            out_filename = next(args, None)
        elif arg == "--seed":
            # With no value at all the C program crashes; report it instead.
            parsed = parse_seed(next(args, ""))
            if parsed is None:
                print("Expected a hexidecimal number after --seed parameter", end="")
                return 1
            seed = parsed
        elif arg == "--holes":
            holes = True
        elif arg == "--pins":
            pins = True
        else:
            print(f"Unknown parameter: {arg}")
            return 1

    if p1_filename is None or out_filename is None or not (holes or pins):
        print(f"Usage: {argv[0]} <--p1 filename> <--out filename> [--seed hexadecimal] [--holes] [--pins]")
        print("  --holes : randomizes the order of the holes")
        print("  --pins  : generates new pin locations for each hole")
        return 1

    try:
        with open(p1_filename, "rb") as f:
            data = bytearray(f.read())
    except OSError:
        print(f"Unable to open p1 file: {p1_filename}")
        return 1

    actual_sha1 = hashlib.sha1(data).hexdigest()
    if actual_sha1 != EXPECTED_SHA1:
        print(f"Expected p1 SHA1 to be {EXPECTED_SHA1} but it was {actual_sha1}")
        return 1

    randomize(data, seed, holes, pins)

    try:
        out_file = open(out_filename, "wb")
    except OSError:
        print(f"Couldn't open out file: {out_filename}")
        return 1
    with out_file:
        out_file.write(data)

    print(f"TurfMastRand Version {VERSION_MAJOR}.{VERSION_MINOR}")
    print(f"Seed: {seed:08X}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
