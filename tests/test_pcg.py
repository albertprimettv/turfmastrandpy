import unittest

from turfmastrand import DEFAULT_INC, DEFAULT_STATE, Pcg32

# Generated with the original pcg_basic.c. The (42, 54) row is the published PCG demo output.
# Each row: initstate, initseq, first 8 random(), then boundedrand results per bound.
VECTORS = [
    (0, DEFAULT_INC,
     [174444157, 2543941438, 3225358906, 4049947941, 2241886354, 1518253903, 4010028295, 4222982550],
     {1: [0] * 6, 7: [3, 3, 2, 6, 4, 2], 72: [9, 63, 54, 38, 69, 13],
      2147483649: [1925125048, 2043927814, 1796682072, 781466791, 835436669, 1047921523]}),
    (42, 54,
     [2707161783, 2068313097, 3122475824, 2211639955, 3215226955, 3421331566, 3217466285, 2167406445],
     {1: [0] * 6, 7: [5, 4, 0, 2, 4, 2], 72: [0, 31, 49, 9, 51, 61],
      2147483649: [85587412, 1128404232, 544004037, 1680893138, 1645190127, 250740541]}),
    (0xFFFFFFFF, DEFAULT_INC,
     [914854924, 2062071220, 2454107173, 3325710709, 4078207168, 4047745542, 660126837, 1195429750],
     {1: [0] * 6, 7: [6, 2, 1, 0, 0, 3], 72: [35, 52, 54, 56, 31, 70],
      2147483649: [1758954992, 2118421325, 1214979426, 1846947339, 2005776782, 947640387]}),
    # initstate and initseq wider than the generator state wrap to 64 bits
    (0xDEADBEEFCAFEF00D, DEFAULT_INC,
     [3988844286, 2111083564, 3142512062, 1488850788, 2683874359, 3885258810, 159230184, 2675221874],
     {1: [0] * 6, 7: [5, 3, 1, 0, 3, 1], 72: [43, 36, 25, 19, 18, 20],
      2147483649: [924758823, 1668959079, 219321075, 2045803344, 2084975606, 785857515]}),
]


class Pcg32Test(unittest.TestCase):
    def test_initial_state_is_pcg32_initializer(self):
        rng = Pcg32()
        self.assertEqual(rng.state, 0x853C49E6748FEA9B)
        self.assertEqual(rng.inc, 0xDA3E39CB94B95BDB)
        self.assertEqual((rng.state, rng.inc), (DEFAULT_STATE, DEFAULT_INC))

    def test_srandom_forces_odd_increment(self):
        rng = Pcg32()
        rng.srandom(1, 54)
        self.assertEqual(rng.inc, 109)
        rng.srandom(1, 0xFFFFFFFFFFFFFFFF)  # shifts out the top bit
        self.assertEqual(rng.inc, 0xFFFFFFFFFFFFFFFF)

    def test_random_matches_c(self):
        for state, seq, expected, _ in VECTORS:
            with self.subTest(state=state, seq=seq):
                rng = Pcg32()
                rng.srandom(state, seq)
                self.assertEqual([rng.random() for _ in expected], expected)

    def test_boundedrand_matches_c(self):
        # The C generator draws every bound's values from one continuing stream.
        for state, seq, expected, bounded in VECTORS:
            with self.subTest(state=state):
                rng = Pcg32()
                rng.srandom(state, seq)
                for _ in expected:
                    rng.random()
                for bound, values in bounded.items():
                    self.assertEqual([rng.boundedrand(bound) for _ in values], values, bound)

    def test_outputs_fit_in_32_bits_and_state_in_64(self):
        rng = Pcg32()
        rng.srandom(0xFFFFFFFFFFFFFFFF, 0xFFFFFFFFFFFFFFFF)
        for _ in range(1000):
            self.assertTrue(0 <= rng.random() <= 0xFFFFFFFF)
            self.assertTrue(0 <= rng.state <= 0xFFFFFFFFFFFFFFFF)

    def test_boundedrand_in_range(self):
        rng = Pcg32()
        rng.srandom(7, DEFAULT_INC)
        for bound in (1, 2, 3, 72, 0x80000001, 0xFFFFFFFF):
            for _ in range(200):
                self.assertLess(rng.boundedrand(bound), bound)

    def test_same_seed_same_stream(self):
        a, b = Pcg32(), Pcg32()
        a.srandom(99, DEFAULT_INC)
        b.srandom(99, DEFAULT_INC)
        self.assertEqual([a.random() for _ in range(100)], [b.random() for _ in range(100)])


if __name__ == "__main__":
    unittest.main()
