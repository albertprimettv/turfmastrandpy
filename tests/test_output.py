"""General properties of the randomized ROM.

Needs the real ROM (200-p1.p1, or $TURFMASTRAND_ROM); skipped without it.
"""

import unittest

import turfmastrand as t
from tests.common import ROM_PATH, load_rom, randomized, rom_available


@unittest.skipUnless(rom_available(), "200-p1.p1 not found (set TURFMASTRAND_ROM)")
class OutputTest(unittest.TestCase):
    def test_output_is_deterministic_and_size_preserving(self):
        a = randomized(0x1234, ["--holes", "--pins"])
        b = randomized(0x1234, ["--holes", "--pins"])
        self.assertEqual(a, b)
        self.assertEqual(len(a), len(load_rom()))
        self.assertNotEqual(a, randomized(0x1235, ["--holes", "--pins"]))

    def test_input_is_not_modified_on_disk(self):
        before = load_rom()
        randomized(1, ["--holes"])
        with open(ROM_PATH, "rb") as f:
            self.assertEqual(f.read(), before)

    def test_banner_and_watermark(self):
        seed = 0xABCDEF01
        out = randomized(seed, ["--pins"])
        title = b"TurfMastRand.PY v0.2 0xABCDEF01"
        # The watermark is written after the final byte swap, so it's plain ASCII.
        self.assertEqual(out[0xFFFC0:0x100000], title.ljust(64, b"\0"))
        # The banner is stored byte-swapped, with the 0xFE terminator.
        swapped = bytearray(out)
        t.byteswap(swapped)
        self.assertEqual(bytes(swapped[0xFFF80:0xFFFC0]), (title + b"\xfe").ljust(64, b"\0"))
        self.assertEqual(t.read32(swapped, 0x17EEDE), 0x2FFF80)
        self.assertEqual(t.read32(swapped, 0x17EECE), 0x2FFF80)
        self.assertEqual(t.read16(swapped, 0x17EEE6), 0x7097)
        self.assertEqual(t.read16(swapped, 0x17EECA), 0x7097)

    def test_holes_only_and_pins_only_change_different_data(self):
        original = load_rom()
        holes = randomized(77, ["--holes"])
        pins = randomized(77, ["--pins"])
        both = randomized(77, ["--holes", "--pins"])
        self.assertNotEqual(holes, pins)
        self.assertNotEqual(both, holes)
        self.assertNotEqual(both, pins)
        self.assertNotEqual(holes, original)


if __name__ == "__main__":
    unittest.main()
