"""Regenerates tests/golden.json from the original C program.

    python3.9 -m tests.make_golden

Only needed if the C program's behaviour is meant to change. Needs the C sources,
a C compiler and the real ROM.
"""

import hashlib
import json
import os
import random
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

from tests import cref
from tests.common import EDGE_SEEDS, MODES, PIN_ROUNDING_SEEDS, ROM_PATH, TESTS, load_rom


def golden_cases():
    rng = random.Random(20241224)
    seeds = EDGE_SEEDS + ["%x" % rng.getrandbits(32) for _ in range(12)]
    cases = [(s, m) for s in seeds for m in MODES]
    cases += [(s, ["--pins"]) for s in PIN_ROUNDING_SEEDS]
    return cases


def main() -> int:
    reason = cref.unavailable_reason()
    if reason:
        print(reason)
        return 1
    load_rom()
    cref.executable()

    def one(case):
        seed, flags = case
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "out")
            p = cref.run(["--p1", ROM_PATH, "--out", out, "--seed", seed] + flags)
            assert p.returncode == 0, p
            with open(out, "rb") as f:
                digest = hashlib.sha1(f.read()).hexdigest()
        return {"seed": seed, "flags": flags, "sha1": digest, "stdout": p.stdout.decode()}

    with ThreadPoolExecutor(max_workers=min(8, os.cpu_count() or 1)) as pool:
        cases = list(pool.map(one, golden_cases()))
    with open(os.path.join(TESTS, "golden.json"), "w") as f:
        json.dump({"rom_sha1": "e7ef87e1de21d2bb17ef17bb08657e92363f0e9a", "cases": cases}, f, indent=1)
        f.write("\n")
    print("wrote %d cases" % len(cases))
    cref.cleanup()
    return 0


if __name__ == "__main__":
    sys.exit(main())
