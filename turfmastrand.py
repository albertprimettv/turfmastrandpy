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
VERSION_MINOR = 2

EXPECTED_SHA1 = "e7ef87e1de21d2bb17ef17bb08657e92363f0e9a"

HOLES_PER_COURSE = 18
COURSE_COUNT = 4
HOLE_COUNT = HOLES_PER_COURSE * COURSE_COUNT

# Per-course hole info tables, in course order.
HOLE_INFO_OFFSETS = (0x157B6C, 0x157EFC, 0x1580C4, 0x157D34)
HOLE_INFO_STRIDE = 24

# The scorecard's par rows are sprite frames, not text: this table holds a frame
# pointer for the front and back nine of each course, in course order.
SCORECARD_PAR_FRAMES = 0x177520
# Unused (zero filled) space for the replacement frames, up to the banner at 0xFFF80.
SCORECARD_FRAME_SPACE = 0xFFA70
# Position of the par row relative to the sprite's origin, as in the original frames.
SCORECARD_ROW_X = -84
SCORECARD_ROW_Y = 6
# How to draw each digit in the card's 6x6 pixel font: (tile, x, y) for each tile, with
# y pointing down, relative to the digit's top left corner. Only 3, 4 and 5 have a tile
# of their own. The others are made by stacking unrelated tiles whose pixels all lie
# within the digit and together cover it, which works because they're drawn all black.
SCORECARD_DIGITS = (
    ((0x6EE5, -3, -4), (0xAB96, 0, 1), (0xFA2A, -14, -1), (0x6EDD, -3, 1)),  # 0
    ((0x3A3C, -12, -10), (0x763F, -12, 1)),  # 1
    ((0x6EE5, -3, -4), (0x9910, -2, -9), (0x6D8D, -1, 0), (0x6956, -4, -2)),  # 2
    ((0x6C29, -9, 0),),  # 3
    ((0x6C27, -3, 0),),  # 4
    ((0x6C3C, -3, 0),),  # 5
    ((0x6C2A, -11, 0), (0xFA2A, -14, -1), (0x7081, -10, -10)),  # 6
    ((0xDB1A, 0, 0), (0xDF65, 4, 0), (0xA4C5, -12, -1)),  # 7
    ((0x6C2A, -11, 0), (0x2B2B, 0, -12), (0xA067, -10, -10), (0x951C, 0, 2)),  # 8
    ((0x29DF, 0, -12), (0x9AF9, 2, -12), (0xE77E, 4, -5), (0x6EDD, -3, 1)),  # 9
)
# The par rows share a palette with the card, so they get an all black one of their own.
# These are the operands of the two "move.w #$198,d1" that select it.
SCORECARD_PALETTE_IDS = (0x17688A, 0x1768BA)
SCORECARD_PALETTE_SPACE = 0xFFA30
# 68000 address of the game's palettes: 16 colours of 4 bytes each.
PALETTE_BANK = 0xAD730
PALETTE_SIZE = 64

# The game's code assumes a par of 36 for nine holes and 72 for eighteen. This table of
# {u16 front nine, u16 all 18} for each course, followed by PAR_CODE, replaces that.
PAR_TOTALS_SPACE = 0xFF9A0
PAR_CODE = bytes.fromhex(
    # lookup: d6 = par total of the current course; d6 is 0 for the front nine, 2 for 18
    "48E78040"      # 00  movem.l d0/a1,-(a7)
    "30390010D4B8"  # 04  move.w  $10D4B8.l,d0      course index
    "E548"          # 0A  lsl.w   #2,d0
    "D046"          # 0C  add.w   d6,d0
    "43FAFFE0"      # 0E  lea     table(pc),a1
    "3C310000"      # 12  move.w  (a1,d0.w),d6
    "4CDF0201"      # 16  movem.l (a7)+,d0/a1
    "4E75"          # 1A  rts
    # nine_colour: replaces move.w #$24,$5c(a0)
    "2F06"          # 1C  move.l  d6,-(a7)
    "7C00"          # 1E  moveq   #0,d6
    "6004"          # 20  bra.s   $26
    # round_colour: replaces move.w #$48,$5c(a0)
    "2F06"          # 22  move.l  d6,-(a7)
    "7C02"          # 24  moveq   #2,d6
    "6100FFD8"      # 26  bsr.w   lookup
    "3146005C"      # 2A  move.w  d6,$5c(a0)
    "2C1F"          # 2E  move.l  (a7)+,d6
    "4E75"          # 30  rts
    # nine_sum: d7 = strokes for nine holes, adjusted so that 36 means par
    "4EB900073B46"  # 32  jsr     $73B46.l
    "7C00"          # 38  moveq   #0,d6
    "6100FFC4"      # 3A  bsr.w   lookup
    "9E06"          # 3E  sub.b   d6,d7
    "06070024"      # 40  addi.b  #$24,d7
    "4E75"          # 44  rts
    # round_sum: d7 = strokes for 18 holes, adjusted so that 72 means par
    "4EB900073B28"  # 46  jsr     $73B28.l
    "7C02"          # 4C  moveq   #2,d6
    "6100FFB0"      # 4E  bsr.w   lookup
    "9E06"          # 52  sub.b   d6,d7
    "06070048"      # 54  addi.b  #$48,d7
    "4E75"          # 58  rts
    # high_score: replaces subi.b #$48,d0 and moveq #4,d1
    "2F06"          # 5A  move.l  d6,-(a7)
    "7C02"          # 5C  moveq   #2,d6
    "6100FFA0"      # 5E  bsr.w   lookup
    "9006"          # 62  sub.b   d6,d0
    "2C1F"          # 64  move.l  (a7)+,d6
    "7204"          # 66  moveq   #4,d1
    "4E75"          # 68  rts
)
# For each routine in PAR_CODE, the 6-byte instructions to replace with a call to it.
PAR_CALLS = {
    # colours of the OUT and TOTAL scores: one player, then each of two players
    0x1C: (0x17609C, 0x1760C4, 0x17624A, 0x176272, 0x1763FA, 0x176422),
    0x22: (0x176158, 0x176192, 0x1761BE, 0x176306, 0x176340, 0x17636C, 0x1764B6, 0x1764F0, 0x17651C),
    # sound cue after the front nine
    0x32: (0x17668C, 0x1766C2, 0x1766D8),
    # whether a score makes the high score table
    0x46: (0x173BC6, 0x173BE4, 0x173C2C, 0x173C36),
    # the score to par stored in the high score table
    0x5A: (0x173DDE,),
}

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


def scorecard_par_frame(pars: Sequence[int], total: int) -> bytes:
    """Build the sprite frame for one par row: nine pars and a two-digit total.

    A frame is {u8 parts, u8 flags}, then {s16 x, s16 y, u8 columns, u8 rows,
    u16 tiles[]} for each part, with y pointing up. Every tile gets its own part.
    """
    tens, ones = divmod(total, 10)
    digits = [(3 + 19 * hole, par) for hole, par in enumerate(pars)] + [(176, tens), (183, ones)]

    parts = [struct.pack(">hhBBH", SCORECARD_ROW_X + left + x, SCORECARD_ROW_Y - y, 1, 1, tile)
             for left, digit in digits for tile, x, y in SCORECARD_DIGITS[digit]]
    return struct.pack(">BB", len(parts), 0) + b"".join(parts)


def course_pars(data: bytearray, hole_info_offset: int) -> List[int]:
    return [data[read_pointer(data, hole_info_offset + hole * HOLE_INFO_STRIDE) + 1]
            for hole in range(HOLES_PER_COURSE)]


def patch_scorecard(data: bytearray) -> None:
    """Make the scorecard's par rows match the holes now on each course."""
    frame_offset = SCORECARD_FRAME_SPACE
    pointer_offset = SCORECARD_PAR_FRAMES
    for hole_info_offset in HOLE_INFO_OFFSETS:
        pars = course_pars(data, hole_info_offset)
        # The back nine's row shows the total for all 18 holes.
        for row, total in ((pars[:9], sum(pars[:9])), (pars[9:], sum(pars))):
            frame = scorecard_par_frame(row, total)
            data[frame_offset:frame_offset + len(frame)] = frame
            # The first half of the file is mapped at 0x200000.
            write32(data, pointer_offset, 0x200000 + frame_offset)
            frame_offset += len(frame)
            pointer_offset += 4

    data[SCORECARD_PALETTE_SPACE:SCORECARD_PALETTE_SPACE + PALETTE_SIZE] = bytes(PALETTE_SIZE)
    # Palettes are selected by index, and this one lies beyond the end of the bank.
    palette_id = (0x200000 + SCORECARD_PALETTE_SPACE - PALETTE_BANK) // PALETTE_SIZE
    for offset in SCORECARD_PALETTE_IDS:
        write16(data, offset, palette_id)


def patch_par_totals(data: bytearray) -> None:
    """Make the game compare total scores with each course's par, not 36 and 72."""
    table = b""
    for hole_info_offset in HOLE_INFO_OFFSETS:
        pars = course_pars(data, hole_info_offset)
        table += struct.pack(">HH", sum(pars[:9]), sum(pars))
    block = table + PAR_CODE
    data[PAR_TOTALS_SPACE:PAR_TOTALS_SPACE + len(block)] = block
    for routine, offsets in PAR_CALLS.items():
        address = 0x200000 + PAR_TOTALS_SPACE + len(table) + routine
        for offset in offsets:
            write16(data, offset, 0x4EB9)  # jsr address.l
            write32(data, offset + 2, address)


def randomize(data: bytearray, seed: int, holes: bool, pins: bool) -> None:
    """Apply the randomizer in place to a verified p1 image."""
    rng = Pcg32()
    byteswap(data)

    # The seed is a uint32_t in C, so these additions wrap at 32 bits.
    if holes:
        rng.srandom((seed + 0x100000) & MASK32, DEFAULT_INC)
        randomize_holes(rng, data)
        patch_scorecard(data)
        patch_par_totals(data)
    if pins:
        rng.srandom((seed + 0x200000) & MASK32, DEFAULT_INC)
        for offset in HOLE_INFO_OFFSETS:
            randomize_pins(rng, data, offset)

    # patch the title screen banner with the program version and seed
    title = b"TurfMastRand.PY v%d.%d 0x%08X" % (VERSION_MAJOR, VERSION_MINOR, seed)
    banner = title + b"\xFE"
    data[0xFFF80:0xFFF80 + len(banner)] = banner
    write32(data, 0x17EEDE, 0x2FFF80)
    write16(data, 0x17EEE6, 0x7097)
    write32(data, 0x17EECE, 0x2FFF80)
    write16(data, 0x17EECA, 0x7097)

    byteswap(data)

    # place the same text in the rom as a human readable watermark
    data[0xFFFC0:0xFFFC0 + len(title)] = title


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

    print(f"TurfMastRand.py v{VERSION_MAJOR}.{VERSION_MINOR}")
    print(f"Seed: {seed:08X}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
