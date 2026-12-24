"""Command line behaviour: arguments, messages, exit codes, hash check, file errors."""

import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import turfmastrand as t
from tests.common import ROM_PATH, SCRIPT, load_rom, rom_available

USAGE_TAIL = (
    "  --holes : randomizes the order of the holes\n"
    "  --pins  : generates new pin locations for each hole\n"
)


def run_main(*args, argv0="turfmastrand"):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = t.main([argv0] + list(args))
    return code, out.getvalue()


class ArgumentTest(unittest.TestCase):
    def assert_usage(self, *args):
        code, out = run_main(*args, argv0="prog")
        self.assertEqual(code, 1)
        self.assertEqual(
            out,
            "Usage: prog <--p1 filename> <--out filename> [--seed hexadecimal] [--holes] [--pins]\n" + USAGE_TAIL,
        )

    def test_no_arguments(self):
        self.assert_usage()

    def test_missing_pieces(self):
        self.assert_usage("--p1", "a")
        self.assert_usage("--out", "a")
        self.assert_usage("--p1", "a", "--out", "b")  # neither --holes nor --pins
        self.assert_usage("--holes", "--pins", "--out", "b")
        self.assert_usage("--holes", "--p1")  # option without its value
        self.assert_usage("--holes", "--out")

    def test_unknown_parameter(self):
        self.assertEqual(run_main("--bogus"), (1, "Unknown parameter: --bogus\n"))
        self.assertEqual(run_main("--p1", "a", "extra"), (1, "Unknown parameter: extra\n"))

    def test_unknown_parameter_wins_over_usage(self):
        self.assertEqual(run_main("--holes", "--nope")[1], "Unknown parameter: --nope\n")

    def test_bad_seed(self):
        for value in ("xyz", "", "g1", "0x", "-", None):
            with self.subTest(value=value):
                args = ["--seed"] if value is None else ["--seed", value]
                # No trailing newline, as in the C program.
                self.assertEqual(run_main(*args), (1, "Expected a hexidecimal number after --seed parameter"))

    def test_seed_value_is_consumed_even_if_it_looks_like_an_option(self):
        self.assertEqual(run_main("--seed", "--holes")[0], 1)
        self.assertIn("Expected a hexidecimal", run_main("--seed", "--holes")[1])

    def test_missing_input_file(self):
        with tempfile.TemporaryDirectory() as d:
            missing = os.path.join(d, "nope.p1")
            code, out = run_main("--p1", missing, "--out", os.path.join(d, "o"), "--pins")
            self.assertEqual((code, out), (1, "Unable to open p1 file: %s\n" % missing))
            self.assertFalse(os.path.exists(os.path.join(d, "o")))

    def test_input_is_a_directory(self):
        with tempfile.TemporaryDirectory() as d:
            code, out = run_main("--p1", d, "--out", os.path.join(d, "o"), "--pins")
            self.assertEqual((code, out), (1, "Unable to open p1 file: %s\n" % d))

    def test_wrong_hash_is_rejected_before_anything_is_written(self):
        with tempfile.TemporaryDirectory() as d:
            for content, digest in ((b"", "da39a3ee5e6b4b0d3255bfef95601890afd80709"),
                                    (b"hello", "aaf4c61ddcc5e8a2dabede0f3b482cd9aea9434d")):
                src, dst = os.path.join(d, "in"), os.path.join(d, "out")
                with open(src, "wb") as f:
                    f.write(content)
                code, out = run_main("--p1", src, "--out", dst, "--holes")
                self.assertEqual(code, 1)
                self.assertEqual(out, "Expected p1 SHA1 to be %s but it was %s\n" % (t.EXPECTED_SHA1, digest))
                self.assertFalse(os.path.exists(dst))

    def test_expected_hash_matches_the_c_constants(self):
        self.assertEqual(
            t.EXPECTED_SHA1, "%08x%08x%08x%08x%08x" % (0xE7EF87E1, 0xDE21D2BB, 0x17EF17BB, 0x08657E92, 0x363F0E9A)
        )


@unittest.skipUnless(rom_available(), "200-p1.p1 not found (set TURFMASTRAND_ROM)")
class RealRomTest(unittest.TestCase):
    def test_success_output_and_file(self):
        with tempfile.TemporaryDirectory() as d:
            dst = os.path.join(d, "out.p1")
            code, out = run_main("--p1", ROM_PATH, "--out", dst, "--seed", "1234", "--holes", "--pins")
            self.assertEqual(code, 0)
            self.assertEqual(out, "TurfMastRand Version 0.1\nSeed: 00001234\n")
            with open(dst, "rb") as f:
                data = f.read()
        self.assertEqual(len(data), len(load_rom()))

    def test_seed_is_printed_as_8_uppercase_hex_digits(self):
        with tempfile.TemporaryDirectory() as d:
            _, out = run_main("--p1", ROM_PATH, "--out", os.path.join(d, "o"), "--seed", "abc", "--pins")
        self.assertTrue(out.endswith("Seed: 00000ABC\n"))

    def test_seed_forms_are_equivalent(self):
        outs = set()
        with tempfile.TemporaryDirectory() as d:
            for text in ("1f", "0x1F", " 1f", "+1f", "1fzz"):
                dst = os.path.join(d, "o")
                code, out = run_main("--p1", ROM_PATH, "--out", dst, "--seed", text, "--pins")
                self.assertEqual(code, 0, text)
                with open(dst, "rb") as f:
                    outs.add((out, f.read()))
        self.assertEqual(len(outs), 1)

    def test_negative_and_oversized_seeds_truncate_to_32_bits(self):
        with tempfile.TemporaryDirectory() as d:
            seeds = {}
            for text in ("-1", "ffffffff", "1ffffffff", "123456789abcdef01"):
                code, out = run_main("--p1", ROM_PATH, "--out", os.path.join(d, "o"), "--seed", text, "--pins")
                self.assertEqual(code, 0)
                seeds[text] = out.splitlines()[-1]
        self.assertEqual(seeds["-1"], "Seed: FFFFFFFF")
        self.assertEqual(seeds["ffffffff"], "Seed: FFFFFFFF")
        self.assertEqual(seeds["1ffffffff"], "Seed: FFFFFFFF")
        self.assertEqual(seeds["123456789abcdef01"], "Seed: FFFFFFFF")  # strtoul overflow saturates

    def test_last_seed_wins(self):
        with tempfile.TemporaryDirectory() as d:
            _, out = run_main("--p1", ROM_PATH, "--out", os.path.join(d, "o"), "--pins", "--seed", "1", "--seed", "2")
        self.assertTrue(out.endswith("Seed: 00000002\n"))

    def test_unwritable_output(self):
        with tempfile.TemporaryDirectory() as d:
            dst = os.path.join(d, "no", "such", "dir", "o")
            code, out = run_main("--p1", ROM_PATH, "--out", dst, "--seed", "1", "--pins")
            self.assertEqual((code, out), (1, "Couldn't open out file: %s\n" % dst))

    def test_output_may_overwrite_an_existing_file(self):
        with tempfile.TemporaryDirectory() as d:
            dst = os.path.join(d, "o")
            with open(dst, "wb") as f:
                f.write(b"x" * (len(load_rom()) + 100))  # longer than the ROM
            self.assertEqual(run_main("--p1", ROM_PATH, "--out", dst, "--seed", "1", "--pins")[0], 0)
            self.assertEqual(os.path.getsize(dst), len(load_rom()))

    def test_default_seed_comes_from_the_clock(self):
        def seed_for(now):
            with tempfile.TemporaryDirectory() as d, mock.patch.object(t.time, "time", return_value=now):
                return run_main("--p1", ROM_PATH, "--out", os.path.join(d, "o"), "--pins")[1].splitlines()[-1]

        self.assertEqual(seed_for(1700000000), seed_for(1700000000.9))  # time(NULL) truncates
        self.assertNotEqual(seed_for(1700000000), seed_for(1700000001))
        self.assertEqual(t.default_seed(), t.default_seed())

    def test_default_seed_value(self):
        # time(NULL)=0 seeds the default stream; its first output is the C program's 174444157.
        with mock.patch.object(t.time, "time", return_value=0):
            self.assertEqual(t.default_seed(), 174444157)

    def test_runs_as_a_script(self):
        with tempfile.TemporaryDirectory() as d:
            p = subprocess.run(
                [sys.executable, "-B", SCRIPT, "--p1", ROM_PATH, "--out", os.path.join(d, "o"), "--seed", "7", "--holes"],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, cwd=d)
            self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "TurfMastRand Version 0.1\nSeed: 00000007\n", ""))

    def test_script_usage_exit_code(self):
        p = subprocess.run([sys.executable, "-B", SCRIPT], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           universal_newlines=True)
        self.assertEqual(p.returncode, 1)
        self.assertTrue(p.stdout.startswith("Usage: %s <--p1 filename>" % SCRIPT))


if __name__ == "__main__":
    unittest.main()
