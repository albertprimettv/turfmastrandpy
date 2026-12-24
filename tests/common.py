"""Shared helpers for the test suite."""

import hashlib
import os
import sys
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import turfmastrand  # noqa: E402  (needs ROOT on sys.path)

ROM_PATH = os.environ.get("TURFMASTRAND_ROM", os.path.join(ROOT, "200-p1.p1"))
SCRIPT = os.path.join(ROOT, "turfmastrand.py")

# Edge seeds: zero, one, uint32 wraparound for both the +0x100000 and +0x200000 offsets.
EDGE_SEEDS = ["0", "1", "ffffffff", "ffefffff", "fff00000", "ffe00000", "ffdfffff", "deadbeef"]


def rom_available() -> bool:
    return os.path.exists(ROM_PATH)


_rom_cache = []


def load_rom() -> bytes:
    """The real p1 ROM, verified against the hash the program expects."""
    if not _rom_cache:
        with open(ROM_PATH, "rb") as f:
            data = f.read()
        if hashlib.sha1(data).hexdigest() != turfmastrand.EXPECTED_SHA1:
            raise RuntimeError("%s does not have the expected SHA1" % ROM_PATH)
        _rom_cache.append(data)
    return _rom_cache[0]


def randomized(seed: int, flags) -> bytes:
    data = bytearray(load_rom())
    turfmastrand.randomize(data, seed, "--holes" in flags, "--pins" in flags)
    return bytes(data)


def randomized_without_scorecard(seed: int, flags) -> bytes:
    """The output without the scorecard and par total patches."""
    with mock.patch.object(turfmastrand, "patch_scorecard", lambda data: None), \
            mock.patch.object(turfmastrand, "patch_par_totals", lambda data: None):
        return randomized(seed, flags)
