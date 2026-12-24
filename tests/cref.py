"""Builds the original C program so the port can be compared against it live.

Looks for the C repo in $TURFMASTRAND_C_DIR, else ../turfmastrand next to this one.
Needs gcc (or $CC). Everything is built in a temporary directory.
"""

import os
import re
import shutil
import subprocess
import tempfile
from typing import List, Optional

from tests.common import ROOT

C_DIR = os.environ.get("TURFMASTRAND_C_DIR", os.path.join(os.path.dirname(ROOT), "turfmastrand"))
CC = os.environ.get("CC", "gcc")

# turfmastrand.c is written for MSVC; this is what the repo's own Dockerfile does.
_COMPAT = """#include <stddef.h>
#include <stdio.h>
#define _countof(a) (sizeof(a)/sizeof((a)[0]))
#define sscanf_s sscanf
"""

_workdir = None  # type: Optional[str]
_built = {}


def unavailable_reason() -> Optional[str]:
    if not os.path.exists(os.path.join(C_DIR, "turfmastrand.c")):
        return "C sources not found at %s (set TURFMASTRAND_C_DIR)" % C_DIR
    if shutil.which(CC) is None:
        return "no C compiler (%s) found" % CC
    return None


def _build(name: str, skip_sha_check: bool) -> str:
    global _workdir
    if _workdir is None:
        _workdir = tempfile.mkdtemp(prefix="turfmastrand-c-")
    source = open(os.path.join(C_DIR, "turfmastrand.c")).read()
    if skip_sha_check:
        patched, n = re.subn(r"if \(s_sha1expected\.m_h0 != ", "if (0) if (s_sha1expected.m_h0 != ", source)
        assert n == 1
        source = patched
    main_c = os.path.join(_workdir, name + ".c")
    with open(main_c, "w") as f:
        f.write(source)
    compat = os.path.join(_workdir, "compat.h")
    with open(compat, "w") as f:
        f.write(_COMPAT)
    exe = os.path.join(_workdir, name)
    # -ffp-contract=off: no fused multiply-add, so float math is rounded like MSVC's.
    subprocess.run(
        [CC, "-w", "-O2", "-ffp-contract=off", "-fno-strict-aliasing", "-include", compat,
         "-I" + C_DIR, main_c, os.path.join(C_DIR, "sha1.c"),
         os.path.join(C_DIR, "pcg-c-basic-0.9", "pcg_basic.c"), "-o", exe, "-lm"],
        check=True)
    return exe


def executable(skip_sha_check: bool = False) -> str:
    name = "c_nosha" if skip_sha_check else "c_orig"
    if name not in _built:
        _built[name] = _build(name, skip_sha_check)
    return _built[name]


def run(args: List[str], skip_sha_check: bool = False, cwd: Optional[str] = None) -> "subprocess.CompletedProcess[bytes]":
    return subprocess.run([executable(skip_sha_check)] + args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=cwd)


def cleanup() -> None:
    global _workdir
    if _workdir:
        shutil.rmtree(_workdir, ignore_errors=True)
        _workdir = None
        _built.clear()
