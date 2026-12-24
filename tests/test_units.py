"""Unit tests for the helpers, using small hand-built buffers."""

import struct
import unittest

import turfmastrand as t
from turfmastrand import DEFAULT_INC, Pcg32


class FloatTest(unittest.TestCase):
    def test_f32_rounds_to_single_precision(self):
        self.assertEqual(t.f32(0.1), 0.10000000149011612)
        self.assertEqual(t.f32(0.5), 0.5)
        self.assertEqual(t.f32(16777217.0), 16777216.0)

    def test_two_pi_is_the_float_constant(self):
        self.assertEqual(t.TWO_PI, 6.2831854820251465)

    def test_rand_float_divides_the_float_rounded_value(self):
        class Fixed:
            def __init__(self, value):
                self.value = value

            def random(self):
                return self.value

        self.assertEqual(t.rand_float(Fixed(0)), 0.0)
        self.assertEqual(t.rand_float(Fixed(0x80000000)), 0.5)
        # (float)0xFFFFFFFF is 2**32, so the C code can return exactly 1.0
        self.assertEqual(t.rand_float(Fixed(0xFFFFFFFF)), 1.0)

    def test_float_trig_is_single_precision(self):
        for x in (0.0, 0.5, 1.0, 3.0, 6.2831854820251465):
            self.assertEqual(t.cosf(x), t.f32(t.cosf(x)))
            self.assertEqual(t.sinf(x), t.f32(t.sinf(x)))
        self.assertEqual(t.cosf(0.0), 1.0)
        self.assertEqual(t.sinf(0.0), 0.0)


class ByteswapTest(unittest.TestCase):
    def test_swaps_each_word(self):
        data = bytearray(b"\x01\x02\x03\x04\x05\x06")
        t.byteswap(data)
        self.assertEqual(data, b"\x02\x01\x04\x03\x06\x05")

    def test_odd_length_leaves_last_byte(self):
        data = bytearray(b"\x01\x02\x03")
        t.byteswap(data)
        self.assertEqual(data, b"\x02\x01\x03")

    def test_empty(self):
        data = bytearray()
        t.byteswap(data)
        self.assertEqual(data, b"")

    def test_is_its_own_inverse(self):
        data = bytearray(range(256))
        t.byteswap(data)
        self.assertNotEqual(data, bytearray(range(256)))
        t.byteswap(data)
        self.assertEqual(data, bytearray(range(256)))


class ReadWriteTest(unittest.TestCase):
    def test_big_endian_access(self):
        data = bytearray(8)
        t.write16(data, 1, 0x1234)
        t.write32(data, 3, 0xAABBCCDD)
        self.assertEqual(data, b"\x00\x12\x34\xaa\xbb\xcc\xdd\x00")
        self.assertEqual(t.read16(data, 1), 0x1234)
        self.assertEqual(t.read32(data, 3), 0xAABBCCDD)

    def test_read_pointer_maps_68k_address_to_file_offset(self):
        data = bytearray(4)
        t.write32(data, 0, 0x00157B6C | 0x100000 ^ 0)  # bit 20 is already set
        self.assertEqual(t.read_pointer(data, 0), 0x57B6C)
        t.write32(data, 0, 0x00257B6C)
        self.assertEqual(t.read_pointer(data, 0), 0x357B6C)


def identity():
    return list(range(t.HOLE_COUNT))


class ShuffleTest(unittest.TestCase):
    def make(self, stride):
        # Four tables with a distinct byte value in every hole record.
        offsets = [0, 100 * stride, 200 * stride, 300 * stride]
        data = bytearray(400 * stride)
        for course, offset in enumerate(offsets):
            for hole in range(18):
                start = offset + hole * stride
                data[start:start + stride] = bytes([course * 18 + hole + 1]) * stride
        return data, offsets

    def test_identity_changes_nothing(self):
        data, offsets = self.make(4)
        before = bytes(data)
        t.shuffle(identity(), data, offsets, 4, 4)
        self.assertEqual(data, before)

    def test_moves_records_across_tables(self):
        data, offsets = self.make(4)
        order = identity()
        order[0], order[40] = 40, 0  # course 0 hole 0 <-> course 2 hole 4
        t.shuffle(order, data, offsets, 4, 4)
        self.assertEqual(data[offsets[2] + 4 * 4:][:4], bytes([1]) * 4)
        self.assertEqual(data[offsets[0]:][:4], bytes([41]) * 4)

    def test_size_smaller_than_stride_keeps_trailing_bytes(self):
        data, offsets = self.make(6)
        order = identity()
        order[0], order[1] = 1, 0
        t.shuffle(order, data, offsets, 4, 6)
        self.assertEqual(data[0:6], bytes([2]) * 4 + bytes([1]) * 2)
        self.assertEqual(data[6:12], bytes([1]) * 4 + bytes([2]) * 2)

    def test_full_permutation_is_applied_from_a_snapshot(self):
        data, offsets = self.make(4)
        order = [(i + 1) % 72 for i in range(72)]  # rotate every hole by one
        t.shuffle(order, data, offsets, 4, 4)
        for old in range(72):
            new = order[old]
            nc, nh = divmod(new, 18)
            self.assertEqual(data[offsets[nc] + nh * 4], old + 1)


class ReindexTest(unittest.TestCase):
    def order(self):
        order = identity()
        order[0], order[19] = 19, 0  # (0,1) <-> (1,2)
        return order

    def test_reindex16_remaps_and_stops_at_terminator(self):
        data = bytearray(struct.pack(">5H", 0x0001, 0x0102, 0xFFFF, 0x0001, 0))
        t.reindex16(self.order(), data, 0, 1, 0xFFFF)
        self.assertEqual(struct.unpack(">5H", data), (0x0102, 0x0001, 0xFFFF, 0x0001, 0))

    def test_reindex16_stride_and_count(self):
        data = bytearray(struct.pack(">6H", 0x0001, 0xAAAA, 0x0102, 0xBBBB, 0x0001, 0xCCCC))
        t.reindex16(self.order(), data, 0, 2, 0xFFFF, 2)
        self.assertEqual(struct.unpack(">6H", data), (0x0102, 0xAAAA, 0x0001, 0xBBBB, 0x0001, 0xCCCC))

    def test_reindex16_zero_terminator(self):
        data = bytearray(struct.pack(">3H", 0x0001, 0x0000, 0x0001))
        t.reindex16(self.order(), data, 0, 1, 0x0000)
        self.assertEqual(struct.unpack(">3H", data), (0x0102, 0x0000, 0x0001))

    def test_reindex32_remaps_and_stops_at_terminator(self):
        data = bytearray(struct.pack(">4I", 0x00000001, 0x00010002, 0xFFFFFFFF, 0x00000001))
        t.reindex32(self.order(), data, 0, 1, 0xFFFFFFFF)
        self.assertEqual(struct.unpack(">4I", data), (0x00010002, 0x00000001, 0xFFFFFFFF, 0x00000001))

    def test_reindex32_stride_and_count(self):
        data = bytearray(struct.pack(">4I", 0x00000001, 0xDEADBEEF, 0x00010002, 0xDEADBEEF))
        t.reindex32(self.order(), data, 0, 2, 0, 1)
        self.assertEqual(struct.unpack(">4I", data), (0x00010002, 0xDEADBEEF, 0x00010002, 0xDEADBEEF))


def make_hole_image(object_lists):
    """One course of 18 holes whose object lists are given, laid out like the ROM.

    Returns (data, hole_info_offset). Addresses are stored with bit 20 flipped,
    as read_pointer expects.
    """
    data = bytearray(0x4000)
    info = 0x100
    cursor = 0x1000
    for hole, objects in enumerate(object_lists):
        hole_data, pins, obj = cursor, cursor + 0x10, cursor + 0x60
        cursor += 0x100
        t.write32(data, info + hole * 24, 0x100000 ^ hole_data)
        t.write32(data, hole_data + 2, 0x100000 ^ pins)
        t.write32(data, hole_data + 6, 0x100000 ^ obj)
        for i, (type_, x, y) in enumerate(objects):
            t.write16(data, obj + 6 * i, type_ << 8 | 0x12)
            t.write16(data, obj + 6 * i + 2, x)
            t.write16(data, obj + 6 * i + 4, y)
        t.write16(data, obj + 6 * len(objects), 0xFFFF)
    return data, info


class PatchTreesTest(unittest.TestCase):
    def test_only_tree_types_are_replaced_and_low_byte_kept(self):
        objects = [(0x0, 1, 1), (0x4, 2, 2), (0x5, 3, 3), (0xA, 4, 4), (0x6, 5, 5), (0x3, 6, 6)]
        data, info = make_hole_image([objects] * 18)
        t.patch_trees(data, info, 0x7)
        hole_data = t.read_pointer(data, info)
        obj = t.read_pointer(data, hole_data + 6)
        types = [t.read16(data, obj + 6 * i) for i in range(6)]
        self.assertEqual(types, [0x0012, 0x0712, 0x0712, 0x0712, 0x0612, 0x0312])
        self.assertEqual(t.read16(data, obj + 36), 0xFFFF)

    def test_does_not_touch_coordinates(self):
        data, info = make_hole_image([[(0x4, 0x1234, 0x5678)]] * 18)
        t.patch_trees(data, info, 0x5)
        obj = t.read_pointer(data, t.read_pointer(data, info) + 6)
        self.assertEqual((t.read16(data, obj + 2), t.read16(data, obj + 4)), (0x1234, 0x5678))


class RandomizePinsTest(unittest.TestCase):
    def run_pins(self, seed, green=(1000, 2000)):
        data, info = make_hole_image([[(0x4, 1, 1), (0x0, green[0], green[1]), (0x4, 9, 9)]] * 18)
        rng = Pcg32()
        rng.srandom(seed, DEFAULT_INC)
        t.randomize_pins(rng, data, info)
        pins = []
        for hole in range(18):
            base = t.read_pointer(data, t.read_pointer(data, info + 24 * hole) + 2)
            pins.append([(t.read16(data, base + 4 * i), t.read16(data, base + 4 * i + 2)) for i in range(8)])
        return pins

    def test_pins_stay_within_the_radius_of_the_green(self):
        for hole in self.run_pins(5):
            for x, y in hole:
                self.assertLessEqual((x - 1000) ** 2 + (y - 2000) ** 2, 65 ** 2 + 2)

    def test_deterministic_per_seed(self):
        self.assertEqual(self.run_pins(5), self.run_pins(5))
        self.assertNotEqual(self.run_pins(5), self.run_pins(6))

    def test_uses_the_first_green_object(self):
        data, info = make_hole_image([[(0x4, 1, 1), (0x0, 100, 200), (0x0, 900, 900)]] * 18)
        rng = Pcg32()
        rng.srandom(1, DEFAULT_INC)
        t.randomize_pins(rng, data, info)
        base = t.read_pointer(data, t.read_pointer(data, info) + 2)
        self.assertLess(abs(t.read16(data, base) - 100), 70)

    def test_positions_wrap_to_16_bits(self):
        for hole in self.run_pins(3, green=(0, 0)):
            for x, y in hole:
                self.assertTrue(x <= 70 or x >= 0x10000 - 70)
                self.assertTrue(y <= 70 or y >= 0x10000 - 70)

    def test_consumes_two_randoms_per_pin(self):
        data, info = make_hole_image([[(0x0, 0, 0)]] * 18)
        rng = Pcg32()
        rng.srandom(8, DEFAULT_INC)
        t.randomize_pins(rng, data, info)
        reference = Pcg32()
        reference.srandom(8, DEFAULT_INC)
        for _ in range(18 * 8 * 2):
            reference.random()
        self.assertEqual(rng.random(), reference.random())


class RandomizeHolesTest(unittest.TestCase):
    def test_shuffle_matches_c_loop_and_is_a_permutation(self):
        # The hole order is a Fisher-Yates using `random() % remaining`, not boundedrand.
        captured = []
        original = t.shuffle
        t.shuffle = lambda order, *a: captured.append(list(order))
        try:
            for name in ("reindex16", "reindex32", "patch_trees"):
                setattr(t, "_orig_" + name, getattr(t, name))
                setattr(t, name, lambda *a, **k: None)
            rng = Pcg32()
            rng.srandom(0x100000, DEFAULT_INC)
            t.randomize_holes(rng, bytearray())
        finally:
            t.shuffle = original
            for name in ("reindex16", "reindex32", "patch_trees"):
                setattr(t, name, getattr(t, "_orig_" + name))
                delattr(t, "_orig_" + name)
        self.assertEqual(len(captured), 4)
        self.assertTrue(all(c == captured[0] for c in captured))
        self.assertEqual(sorted(captured[0]), list(range(72)))

        expected = list(range(72))
        ref = Pcg32()
        ref.srandom(0x100000, DEFAULT_INC)
        for i in range(71):
            j = i + ref.random() % (72 - i)
            expected[i], expected[j] = expected[j], expected[i]
        self.assertEqual(captured[0], expected)


class ParseSeedTest(unittest.TestCase):
    # Expected values follow sscanf("%x") into a uint32_t.
    CASES = {
        "1f": 0x1F, "0x1F": 0x1F, "0XaB": 0xAB, "  7": 7, "\t+7": 7, "-1": 0xFFFFFFFF,
        "-0x10": 0xFFFFFFF0, "12zz": 0x12, "0": 0, "00": 0, "fffffffff": 0xFFFFFFFF,
        "123456789abcdef01": 0xFFFFFFFF, "ffffffffffffffff": 0xFFFFFFFF,
        "-ffffffffffffffff": 1, "-123456789abcdef01": 0xFFFFFFFF,  # overflow saturates, unnegated
         "100000000": 0, "deadbeef": 0xDEADBEEF,
    }
    INVALID = ["", "xyz", "g", "+", "-", "0x", "0xg", "+-1", "- 1", "1_0", "\u0661", "\xa01"]

    def test_valid(self):
        for text, want in self.CASES.items():
            with self.subTest(text=text):
                self.assertEqual(t.parse_seed(text), want)

    def test_invalid(self):
        for text in self.INVALID:
            if text in ("1_0", "\u0661", "\xa01"):
                continue  # valid prefixes ("1") or not hex digits; covered below
            with self.subTest(text=text):
                self.assertIsNone(t.parse_seed(text))

    def test_non_ascii_digits_are_not_hex(self):
        self.assertIsNone(t.parse_seed("\u0661"))
        self.assertIsNone(t.parse_seed("\xa01"))
        self.assertEqual(t.parse_seed("1_0"), 1)


if __name__ == "__main__":
    unittest.main()
