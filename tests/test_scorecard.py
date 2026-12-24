"""The scorecard par rows and the par totals written by --holes."""

import struct
import unittest

import turfmastrand as t
from tests.common import EDGE_SEEDS, load_rom, randomized, randomized_without_scorecard, rom_available


def decode(frame):
    """Return (pars, total) for a par row frame, checking the position of every digit."""
    parts = [struct.unpack_from(">hhBBH", frame, 2 + 8 * i) for i in range(frame[0])]
    assert frame[1] == 0
    assert all(columns == rows == 1 for _, _, columns, rows, _ in parts)
    digits = []
    for left in [3 + 19 * hole for hole in range(9)] + [176, 183]:
        for digit, tiles in enumerate(t.SCORECARD_DIGITS):
            want = [(t.SCORECARD_ROW_X + left + x, t.SCORECARD_ROW_Y - y, 1, 1, tile) for tile, x, y in tiles]
            if parts[:len(want)] == want:
                digits.append(digit)
                del parts[:len(want)]
                break
        else:
            raise AssertionError("no digit at x=%d" % left)
    assert not parts
    return digits[:9], digits[9] * 10 + digits[10]


class FrameTest(unittest.TestCase):
    def test_pars_and_total(self):
        pars = [3, 4, 5, 5, 4, 3, 3, 3, 5]
        for total in range(27, 91):
            self.assertEqual(decode(t.scorecard_par_frame(pars, total)), (pars, total))

    def test_frames_fit_below_the_banner(self):
        largest = max(len(t.scorecard_par_frame([4] * 9, total)) for total in range(100))
        self.assertLessEqual(t.SCORECARD_FRAME_SPACE + 8 * largest, 0xFFF80)
        self.assertLessEqual(t.SCORECARD_PALETTE_SPACE + t.PALETTE_SIZE, t.SCORECARD_FRAME_SPACE)


@unittest.skipUnless(rom_available(), "200-p1.p1 not found (set TURFMASTRAND_ROM)")
class RomTest(unittest.TestCase):
    def swapped(self, rom):
        data = bytearray(rom)
        t.byteswap(data)
        return data

    def test_rows_match_the_shuffled_holes(self):
        for text in EDGE_SEEDS + ["1234"]:
            with self.subTest(seed=text):
                data = self.swapped(randomized(int(text, 16), ["--holes"]))
                for course, info in enumerate(t.HOLE_INFO_OFFSETS):
                    pars = [data[t.read_pointer(data, info + 24 * hole) + 1] for hole in range(18)]
                    for nine, total in ((0, sum(pars[:9])), (1, sum(pars))):
                        pointer = t.read32(data, t.SCORECARD_PAR_FRAMES + 8 * course + 4 * nine)
                        self.assertGreaterEqual(pointer, 0x200000)
                        shown = decode(data[pointer - 0x200000:])
                        self.assertEqual(shown, (pars[9 * nine:9 * nine + 9], total))

    def test_patches_the_expected_places_only(self):
        original = self.swapped(load_rom())
        # The replaced operands select the card's palette, and the space is unused.
        for offset in t.SCORECARD_PALETTE_IDS:
            self.assertEqual(bytes(original[offset - 2:offset + 2]), b"\x32\x3c\x01\x98")
        self.assertFalse(any(original[t.PAR_TOTALS_SPACE:0xFFF80]))
        # The replaced instructions are the ones that use 36 and 72, or sum the scores.
        replaced = {0x1C: "317C0024005C", 0x22: "317C0048005C", 0x32: "4EB900073B46",
                    0x46: "4EB900073B28", 0x5A: "040000487204"}
        for routine, offsets in t.PAR_CALLS.items():
            for offset in offsets:
                self.assertEqual(original[offset:offset + 6].hex().upper(), replaced[routine])

        allowed = set(range(t.PAR_TOTALS_SPACE, 0xFFF80))
        allowed.update(range(t.SCORECARD_PAR_FRAMES, t.SCORECARD_PAR_FRAMES + 32))
        for offset in t.SCORECARD_PALETTE_IDS:
            allowed.update((offset, offset + 1))
        for offsets in t.PAR_CALLS.values():
            for offset in offsets:
                allowed.update(range(offset, offset + 6))
        with_patch = self.swapped(randomized(5, ["--holes", "--pins"]))
        without = self.swapped(randomized_without_scorecard(5, ["--holes", "--pins"]))
        changed = {i for i, (a, b) in enumerate(zip(with_patch, without)) if a != b}
        self.assertTrue(changed)
        self.assertLessEqual(changed, allowed)

    def test_par_totals_and_calls(self):
        data = self.swapped(randomized(0x1234, ["--holes"]))
        totals = struct.unpack_from(">8H", data, t.PAR_TOTALS_SPACE)
        self.assertEqual(totals, (35, 70, 39, 75, 35, 71, 36, 72))
        code = t.PAR_TOTALS_SPACE + 16
        self.assertEqual(data[code:code + len(t.PAR_CODE)], t.PAR_CODE)
        self.assertLessEqual(code + len(t.PAR_CODE), t.SCORECARD_PALETTE_SPACE)
        for routine, offsets in t.PAR_CALLS.items():
            for offset in offsets:
                self.assertEqual(t.read16(data, offset), 0x4EB9)
                self.assertEqual(t.read32(data, offset + 2), 0x200000 + code + routine)

    def test_palette_id_points_at_the_new_palette(self):
        data = self.swapped(randomized(5, ["--holes"]))
        for offset in t.SCORECARD_PALETTE_IDS:
            address = t.PALETTE_BANK + t.read16(data, offset) * t.PALETTE_SIZE
            self.assertEqual(address, 0x200000 + t.SCORECARD_PALETTE_SPACE)
        palette = data[t.SCORECARD_PALETTE_SPACE:][:t.PALETTE_SIZE]
        self.assertEqual(palette, bytes(t.PALETTE_SIZE))  # all black

    def test_pins_only_leaves_the_scorecard_alone(self):
        self.assertEqual(randomized(5, ["--pins"]), randomized_without_scorecard(5, ["--pins"]))


if __name__ == "__main__":
    unittest.main()
