"""Live differential tests: build the original C program and compare against it.

Skipped when the C sources or a compiler are missing. tests/golden.json covers the
same ground without them.
"""

import math
import os
import random
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from concurrent.futures import ThreadPoolExecutor

import turfmastrand as t
from tests import cref
from tests.common import EDGE_SEEDS, MODES, PIN_ROUNDING_SEEDS, ROM_PATH, SCRIPT, randomized, rom_available

REASON = cref.unavailable_reason()


def setUpModule():
    if REASON:
        raise unittest.SkipTest(REASON)
    cref.executable()
    cref.executable(skip_sha_check=True)


def tearDownModule():
    cref.cleanup()


def c_output(args, skip_sha_check=False):
    """Run the C program and return (exit code, stdout, output file bytes or None)."""
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, "out")
        p = cref.run(["--out", out] + args, skip_sha_check, cwd=d)
        data = open(out, "rb").read() if os.path.exists(out) else None
    return p.returncode, p.stdout.decode(), data


def py_output(args):
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, "out")
        p = subprocess.run([sys.executable, "-B", SCRIPT, "--out", out] + args,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=d)
        data = open(out, "rb").read() if os.path.exists(out) else None
    return p.returncode, p.stdout.decode(), data


class RngTest(unittest.TestCase):
    def test_pcg32_stream(self):
        src = os.path.join(cref.C_DIR, "pcg-c-basic-0.9")
        with tempfile.TemporaryDirectory() as d:
            prog = os.path.join(d, "rng.c")
            with open(prog, "w") as f:
                f.write('#include "pcg_basic.h"\n#include <stdio.h>\n'
                        "int main(){uint64_t s[]={0,1,0xffffffff,0x100000,1766600000,0xdeadbeefcafef00dULL};"
                        "for(int i=0;i<6;i++){pcg32_srandom(s[i],0xda3e39cb94b95bdbULL);"
                        'for(int j=0;j<5000;j++)printf("%u\\n",pcg32_random());'
                        "uint32_t b[]={1,7,72,1000003,0x80000001u,0xffffffffu};"
                        'for(int k=0;k<6;k++)for(int j=0;j<500;j++)printf("%u\\n",pcg32_boundedrand(b[k]));}}\n')
            exe = os.path.join(d, "rng")
            subprocess.run([cref.CC, "-w", "-O2", "-I" + src, prog, os.path.join(src, "pcg_basic.c"), "-o", exe],
                           check=True)
            want = [int(x) for x in subprocess.run([exe], stdout=subprocess.PIPE).stdout.split()]
        got = []
        for s in (0, 1, 0xFFFFFFFF, 0x100000, 1766600000, 0xDEADBEEFCAFEF00D):
            rng = t.Pcg32()
            rng.srandom(s, t.DEFAULT_INC)
            got += [rng.random() for _ in range(5000)]
            for bound in (1, 7, 72, 1000003, 0x80000001, 0xFFFFFFFF):
                got += [rng.boundedrand(bound) for _ in range(500)]
        self.assertEqual(got, want)


@unittest.skipUnless(rom_available(), "200-p1.p1 not found (set TURFMASTRAND_ROM)")
class OutputTest(unittest.TestCase):
    def test_random_seeds_all_modes(self):
        rng = random.Random(31337)
        seeds = EDGE_SEEDS + ["%x" % rng.getrandbits(32) for _ in range(16)] + PIN_ROUNDING_SEEDS
        cases = [(s, m) for s in seeds for m in MODES]

        def check(case):
            seed, flags = case
            code, out, data = c_output(["--p1", ROM_PATH, "--seed", seed] + flags)
            return case, code, out, data

        with ThreadPoolExecutor(max_workers=min(8, os.cpu_count() or 1)) as pool:
            results = list(pool.map(check, cases))
        for (seed, flags), code, out, data in results:
            with self.subTest(seed=seed, flags=" ".join(flags)):
                self.assertEqual(code, 0)
                self.assertEqual(randomized(t.parse_seed(seed), flags), data)

    def test_pin_rounding_seeds_need_the_c_library_trig(self):
        # Rounding math.cos/math.sin to float is NOT equivalent to cosf/sinf: for these
        # seeds it moves a pin a pixel. This guards the reason cosf/sinf come from libm.
        def plain_cos(x):
            return t.f32(math.cos(x))

        def plain_sin(x):
            return t.f32(math.sin(x))

        for seed in PIN_ROUNDING_SEEDS:
            with self.subTest(seed=seed):
                c_data = c_output(["--p1", ROM_PATH, "--seed", seed, "--pins"])[2]
                self.assertEqual(randomized(int(seed, 16), ["--pins"]), c_data)
                with mock.patch.object(t, "cosf", plain_cos), mock.patch.object(t, "sinf", plain_sin):
                    self.assertNotEqual(randomized(int(seed, 16), ["--pins"]), c_data)

    def test_stdout_matches(self):
        for flags in MODES:
            with self.subTest(flags=flags):
                args = ["--p1", ROM_PATH, "--seed", "c0ffee"] + flags
                self.assertEqual(c_output(args)[:2], py_output(args)[:2])


class CliTest(unittest.TestCase):
    """Same arguments through both programs; messages and exit codes must match."""

    def compare(self, args, skip_sha_check=False):
        c_code, c_out, c_data = c_output(args, skip_sha_check)
        p_code, p_out, p_data = py_output(args)
        # the usage line echoes argv[0]
        c_out = c_out.replace(cref.executable(skip_sha_check), "ARGV0")
        p_out = p_out.replace(SCRIPT, "ARGV0")
        self.assertEqual((p_code, p_out, p_data), (c_code, c_out, c_data), args)

    def test_argument_errors(self):
        rom = ROM_PATH
        for args in ([], ["--bogus"], ["--p1"], ["--p1", rom], ["--p1", rom, "--out"],
                     ["--p1", rom, "--out", "x", "--holes", "--p1"], ["--holes", "--pins"],
                     ["--seed", "xyz"], ["--seed", ""], ["--seed", "--holes"],
                     ["--p1", "/nonexistent/in", "--out", "x", "--pins"], ["--p1", "", "--out", "x", "--pins"],
                     ["--p1", "/dev/null", "--out", "x", "--holes"]):
            # (A directory as --p1 is left out: the C program segfaults on it.)
            with self.subTest(args=args):
                self.compare(list(args))

    def test_wrong_hash_message(self):
        with tempfile.TemporaryDirectory() as d:
            bad = os.path.join(d, "bad.p1")
            with open(bad, "wb") as f:
                f.write(b"not a rom" * 1000)
            self.compare(["--p1", bad, "--holes"])

    @unittest.skipUnless(rom_available(), "200-p1.p1 not found (set TURFMASTRAND_ROM)")
    def test_seed_parsing_matches_sscanf(self):
        seeds = ["1f", "0x1F", "0XaB", "  7", "\t+7", "-1", "-0x10", "12zz", "0x", "0xg", "0", "fffffffff",
                 "123456789abcdef01", "ffffffffffffffff", "-ffffffffffffffff", "-123456789abcdef01", "+-1",
                 "- 1", "+", "g", "1_0", "\u0661", "\xa01"]

        def check(seed):
            args = ["--p1", ROM_PATH, "--seed", seed, "--pins"]
            return seed, c_output(args), py_output(args)

        with ThreadPoolExecutor(max_workers=min(8, os.cpu_count() or 1)) as pool:
            for seed, c, p in pool.map(check, seeds):
                with self.subTest(seed=seed):
                    self.assertEqual(p, c)

    @unittest.skipUnless(rom_available(), "200-p1.p1 not found (set TURFMASTRAND_ROM)")
    def test_default_seed_matches_c_clock_seed(self):
        import time

        before = int(time.time())
        c_seed = c_output(["--p1", ROM_PATH, "--pins"])[1].splitlines()[-1]
        after = int(time.time())
        wanted = set()
        for now in range(before, after + 1):
            with mock.patch.object(t.time, "time", return_value=now):
                wanted.add("Seed: %08X" % t.default_seed())
        self.assertIn(c_seed, wanted)


if __name__ == "__main__":
    unittest.main()
