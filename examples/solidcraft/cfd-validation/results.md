# SolidCraft's flow solver against Ghia, Ghia and Shin (1982)

The lid-driven cavity: a square of air whose lid slides. The tables give u down the middle and v across it at 15 places each, for Re 100, 400 and 1000;
they are entries of [cfd-validation-data-sets](https://github.com/atrettel/cfd-validation-data-sets). Errors are in percent of the lid's speed: the root
mean square over all places, then the worst one and where it is. Left out: v at x = 0.9063 for Re 400, which the source of the table calls probably wrong.

Run on 27 December 2026 with `cfd-solve` 0.19.0, up to six runs at a time on a processor of 12 threads, the card a Tesla V100. The times are for comparison only.

| Re | Solver | Cells | u: rms, worst | v: rms, worst | Time (s) |
|---|---|---|---|---|---|
| 100 | finite volumes, first-order convection (what a case gets if it says nothing) | 32 × 32 | 1.4 %, 2.3 % at 0.453 | 0.9 %, 2.2 % at 0.805 | 24 |
| 100 | finite volumes, first-order convection (what a case gets if it says nothing) | 64 × 64 | 0.6 %, 1.1 % at 0.453 | 0.4 %, 0.7 % at 0.805 | 308 |
| 100 | finite volumes, `bounded_convection` | 32 × 32 | 0.1 %, 0.4 % at 0.953 | 0.3 %, 0.8 % at 0.859 | 29 |
| 100 | finite volumes, `bounded_convection` | 64 × 64 | 0.2 %, 0.4 % at 0.852 | 0.5 %, 0.9 % at 0.859 | 356 |
| 100 | lattice Boltzmann on the graphics card | 32 × 32 × 4² | 1.5 %, 2.9 % at 0.969 | 0.5 %, 0.9 % at 0.859 | 12 |
| 100 | lattice Boltzmann on the graphics card | 64 × 64 × 4² | 0.9 %, 1.6 % at 0.969 | 0.5 %, 0.8 % at 0.859 | 41 |
| 400 | finite volumes, first-order convection (what a case gets if it says nothing) | 32 × 32 | 6.4 %, 13.4 % at 0.281 | 8.0 %, 14.0 % at 0.859 | 50 |
| 400 | finite volumes, first-order convection (what a case gets if it says nothing) | 64 × 64 | 3.6 %, 7.9 % at 0.281 | 4.5 %, 7.6 % at 0.859 | 562 |
| 400 | finite volumes, `bounded_convection` | 32 × 32 | 1.8 %, 3.5 % at 0.172 | 2.2 %, 3.2 % at 0.859 | 66 |
| 400 | finite volumes, `bounded_convection` | 64 × 64 | 0.3 %, 0.6 % at 0.172 | 0.3 %, 0.5 % at 0.859 | 623 |
| 400 | lattice Boltzmann on the graphics card | 32 × 32 × 4² | 1.8 %, 4.0 % at 0.977 | 0.5 %, 0.8 % at 0.805 | 14 |
| 400 | lattice Boltzmann on the graphics card | 64 × 64 × 4² | 1.0 %, 2.1 % at 0.977 | 0.3 %, 0.5 % at 0.945 | 109 |
| 1000 | finite volumes, first-order convection (what a case gets if it says nothing) | 32 × 32 | 10.3 %, 19.5 % at 0.172 | 13.1 %, 19.8 % at 0.906 | 66 |
| 1000 | finite volumes, first-order convection (what a case gets if it says nothing) | 64 × 64 | 6.6 %, 12.5 % at 0.172 | 8.0 %, 12.3 % at 0.156 | 761 |
| 1000 | finite volumes, `bounded_convection` | 32 × 32 | 4.5 %, 8.8 % at 0.102 | 4.5 %, 8.2 % at 0.906 | 138 |
| 1000 | finite volumes, `bounded_convection` | 64 × 64 | 1.1 %, 2.0 % at 0.070 | 0.9 %, 1.5 % at 0.953 | 824 |
| 1000 | lattice Boltzmann on the graphics card | 32 × 32 × 4² | 2.1 %, 5.3 % at 0.977 | 0.7 %, 1.0 % at 0.859 | 39 |
| 1000 | lattice Boltzmann on the graphics card | 64 × 64 × 4² | 1.1 %, 2.7 % at 0.977 | 0.7 %, 1.3 % at 0.953 | 182 |

**What it says**

- The scheme that a case gets if it says nothing, first-order upwind, is good at Re 100 and poor above: at Re 1000 it is off by up to 12 % on 64 x 64 cells and
  by up to 20 % on 32 x 32. The vortex is too slow.
- `"bounded_convection": true` in `config` takes this to 2 % at the worst, for 8 % more time.
- The lattice Boltzmann solver on the card is as good, on 16 times as many cells and in a quarter of the time. Its largest error is right under the lid.

**What it does not say:** nothing about turbulence, heat or air that is let in and out. The flow is laminar and two-dimensional.

Do it again: `python validate.py --out FOLDER --cells 32,64`.
