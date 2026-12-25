# TurfMastRand.py

A randomizer for the Neo Turf Masters ROM. It shuffles the order of the holes and/or generates new pin locations for each hole, then writes a patched copy of the ROM.

This is a Python 3.9+ port of the original C program,
[StiNKzz/turfmastrand](https://github.com/StiNKzz/turfmastrand), with a scorecard fix: after
shuffling, the scorecard shows the correct par for every hole, and totals are scored against the
real par of each course.

Given the same ROM and seed, it makes the same random choices as the C program, so the hole order
and pin positions are the same. The output differs in two ways: the title screen and watermark show
this program's version, and `--holes` also updates the pars on the scorecard and the par totals the
game compares scores with (see [Scorecard pars](#scorecard-pars)).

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
TurfMastRand.py v0.2
Seed: 00001234
```

The randomized ROM shows the program's version and the seed on its title screen. The same text is
stored as a watermark near the end of the first half of the file.

Running the script never creates a `__pycache__` directory. Importing it as a module still can,
unless you use `python3 -B` or set `PYTHONDONTWRITEBYTECODE=1`.

## Scorecard pars

The scorecard shown after holes 9 and 18 doesn't read the par of each hole. The original game
draws each par row as a fixed picture, so after shuffling it would still show the old pars.
With `--holes`, this program builds new par rows, including the OUT and TOTAL pars, from the holes
that ended up on each course.

The game's code also assumes a par of 36 for nine holes and 72 for eighteen. `--holes` patches it
to use the real par of each course for:

- the colour of the OUT and TOTAL scores (under, at, or over par)
- the sound cue on the scorecard after hole 9
- the BEST SCORE table: whether a score gets in, and the score to par it shows

The two-player scorecards below are both from the USA course (Grand Canyon), shuffled with
`--seed 7 --holes`. The holes and the strokes are the same on each:

- **Before:** version 0.1, without the fix. The par rows still show the original holes, with pars of
  36 and 72, and the OUT and TOTAL scores are coloured by those pars.
- **After:** version 0.2. The par rows show the new holes, with pars of 38 and 70, and the OUT and
  TOTAL scores are coloured by the new pars.

Yellow is under par, white is par, and blue is over par:

| Score | Before | After |
|---|---|---|
| Player 1 OUT: 37 | 1 over (blue) | 1 under (yellow) |
| Player 2 OUT: 38 | 2 over (blue) | par (white) |
| Player 1 TOTAL: 70 | 2 under (yellow) | par (white) |
| Player 2 TOTAL: 72 | par (white) | 2 over (blue) |

![Two-player scorecards from the USA course: a shuffled ROM with the original pars, and the same ROM with matching pars](docs/scorecard-before-after.png)

## Files

- `turfmastrand.py`: the whole program, including a port of the PCG32 random number generator.
  It is a single file and can be distributed on its own.
- `LICENSE`: CC0 1.0 Universal for the project, plus the Apache 2.0 license for the bundled PCG code.
- `tests/`: the test suite (see below).
- `docs/`: the image used in this README.

## Tests

Run from the project root:

```
python3.9 -B -m unittest discover -s tests -t .
```

The suite has three parts:

- **Unit tests** (`test_pcg.py`, `test_units.py`, `test_cli.py`) check the random number generator
  against values recorded from the C code, the helper functions, and the command line behaviour.
  They need no ROM.
- **Output tests** (`test_output.py`) check general properties of the randomized ROM, such as the
  same seed always giving the same result. They need `200-p1.p1` in the project root, or the path
  in the `TURFMASTRAND_ROM` environment variable.
- **Scorecard tests** (`test_scorecard.py`) check the par rows and par totals. Most of
  them need the ROM too.

Tests that need a missing ROM are skipped, not failed.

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
wrote and tested the port, the test suite, and this README, using Claude Code. The code was
checked against the original C program during development.

The project is released under CC0 1.0 Universal. The PCG32 generator is by Melissa O'Neill and
is licensed under Apache 2.0. Both license texts, and the PCG copyright notice, are in `LICENSE`.

The screenshots in `docs/` contain artwork from Neo Turf Masters (© 1996 Nazca Corporation). The
artwork belongs to its respective owners, is included only to illustrate the scorecard fix, and
isn't covered by the licenses above.
