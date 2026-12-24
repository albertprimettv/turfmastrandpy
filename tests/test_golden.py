"""Port output against hashes recorded from the original C program (tests/golden.json).

Needs the real ROM (200-p1.p1, or $TURFMASTRAND_ROM); skipped without it.
"""

import hashlib
import json
import os
import unittest

import turfmastrand as t
from tests.common import TESTS, load_rom, randomized, rom_available

with open(os.path.join(TESTS, "golden.json")) as _f:
    GOLDEN = json.load(_f)


@unittest.skipUnless(rom_available(), "200-p1.p1 not found (set TURFMASTRAND_ROM)")
class GoldenTest(unittest.TestCase):
    def test_golden_file_matches_the_expected_rom(self):
        self.assertEqual(GOLDEN["rom_sha1"], t.EXPECTED_SHA1)

    def test_outputs_match_c(self):
        for case in GOLDEN["cases"]:
            with self.subTest(seed=case["seed"], flags=" ".join(case["flags"])):
                out = randomized(t.parse_seed(case["seed"]), case["flags"])
                self.assertEqual(hashlib.sha1(out).hexdigest(), case["sha1"])

    def test_pin_rounding_seeds_are_covered(self):
        from tests.common import PIN_ROUNDING_SEEDS

        covered = {c["seed"] for c in GOLDEN["cases"] if c["flags"] == ["--pins"]}
        self.assertTrue(set(PIN_ROUNDING_SEEDS) <= covered)

    def test_output_is_deterministic_and_size_preserving(self):
        a = randomized(0x1234, ["--holes", "--pins"])
        b = randomized(0x1234, ["--holes", "--pins"])
        self.assertEqual(a, b)
        self.assertEqual(len(a), len(load_rom()))
        self.assertNotEqual(a, randomized(0x1235, ["--holes", "--pins"]))

    def test_input_is_not_modified_on_disk(self):
        before = load_rom()
        randomized(1, ["--holes"])
        with open(os.environ.get("TURFMASTRAND_ROM", t.__file__.replace("turfmastrand.py", "200-p1.p1")), "rb") as f:
            self.assertEqual(f.read(), before)

    def test_banner_and_watermark(self):
        seed = 0xABCDEF01
        out = randomized(seed, ["--pins"])
        # The watermark is written after the final byte swap, so it's plain ASCII.
        self.assertEqual(out[0xFFFE0:0xFFFE0 + 32], b"TurfMastRandV0.1SeedABCDEF01GLHF")
        # The banner is stored byte-swapped, with the 0xFE terminator.
        swapped = bytearray(out)
        t.byteswap(swapped)
        self.assertEqual(bytes(swapped[0xFFFC0:0xFFFC0 + 32]), b"TurfMastRand V0.1 Seed ABCDEF01\xfe")
        self.assertEqual(t.read32(swapped, 0x17EEDE), 0x2FFFC0)
        self.assertEqual(t.read32(swapped, 0x17EECE), 0x2FFFC0)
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
