# TurfMastRand (Python)

A randomizer for the Neo Turf Masters ROM. It shuffles the order of the holes and/or generates new pin locations for each hole, then writes a patched copy of the ROM.

This is a Python 3.9+ port of the C program `turfmastrand.c`. The original C program and its
companion `sha1.c` and `pcg-c-basic-0.9` sources live in the
[turfmastrand](https://github.com/StiNKzz/turfmastrand) project.

The port is intended to be byte-for-byte identical to the C program. Given the same ROM and
seed, it produces the same output file, including the same random number sequence.

## Requirements

- Python 3.9 or newer. Only the standard library is used.
- A copy of the input ROM, `200-p1.p1`. It is not included in this repository. The program
  refuses any file whose SHA1 is not `e7ef87e1de21d2bb17ef17bb08657e92363f0e9a`.

## Usage

```
./turfmastrand.py --p1 200-p1.p1 --out randomized.p1 [--seed HEX] [--holes] [--pins]
```

| Option | Meaning |
|---|---|
| `--p1 FILE` | Input ROM (`200-p1.p1`). Required. |
| `--out FILE` | Where to write the randomized ROM. Required. |
| `--seed HEX` | Seed as a hexadecimal number. Optional; if omitted, a seed is derived from the current time. |
| `--holes` | Randomize the order of the holes. |
| `--pins` | Generate new pin locations for each hole. |

At least one of `--holes` or `--pins` is required. The program prints the version and the seed
used, so you can reproduce a result later:

```
$ ./turfmastrand.py --p1 200-p1.p1 --out out.p1 --seed 1234 --holes --pins
TurfMastRand Version 0.1
Seed: 00001234
```

The randomized ROM also has the seed written into its title screen banner and a watermark near
the end of the file.

Running the script never creates a `__pycache__` directory. Importing it as a module still can,
unless you use `python3 -B` or set `PYTHONDONTWRITEBYTECODE=1`.

## Files

- `turfmastrand.py`: the whole program, including a port of the PCG32 random number generator.
  It is a single file and can be distributed on its own.
- `LICENSE`: CC0 1.0 Universal for the project, plus the Apache 2.0 license for the bundled PCG code.
- `tests/`: the test suite (see below).

## Tests

Run from the project root:

```
python3.9 -B -m unittest discover -s tests -t .
```

The suite has three layers:

- **Unit tests** (`test_pcg.py`, `test_units.py`, `test_cli.py`) check the random number generator
  against values recorded from the C code, the helper functions, and the command line behaviour.
  They need no ROM.
- **Golden tests** (`test_golden.py`) compare output hashes for 79 seed and option combinations
  against `tests/golden.json`, which was recorded from the C program. They need `200-p1.p1` in the
  project root, or the path in the `TURFMASTRAND_ROM` environment variable.
- **C reference tests** (`test_c_reference.py`) build the original C program and compare it live.
  They need gcc and the C sources, found at `../turfmastrand` or in `TURFMASTRAND_C_DIR`.

Tests that need a missing ROM or compiler are skipped, not failed.

To regenerate `tests/golden.json`, run `python3.9 -m tests.make_golden`. Only do this if the C
program's behaviour is meant to change.

## Notes on exact compatibility

- Random numbers come from a port of the same PCG32 generator, seeded the same way.
- Pin positions use the C library's single-precision `cosf` and `sinf` when they are available.
  Python's own `math.cos` and `math.sin` round differently for a few seeds, which moves a pin by
  one unit. Platforms differ in their `cosf`/`sinf` implementations, so a small number of
  `--pins` seeds could produce different pin positions on different operating systems.
- A `--seed` with no value is reported as an error. The C program crashes in that case.

## Credits and license

The Python port is based on [StiNKzz/turfmastrand](https://github.com/StiNKzz/turfmastrand).

This repository was developed with the help of Claude, an AI model made by Anthropic. Claude
wrote and tested the port, the test suite and this README, using Claude Code. The code was
checked against the original C program as described above.

The project is released under CC0 1.0 Universal. The PCG32 generator is by Melissa O'Neill and
is licensed under Apache 2.0. Both license texts, and the PCG copyright notice, are in `LICENSE`.
