# ct-scanner: a dummy CT scanner as a load test

A made-up computed-tomography scanner, not a model of any product. It exists to put a large, mixed system on
embeddyn and see what the emulation costs as it grows.

| Part of the scanner | How it is emulated | Files |
|---|---|---|
| Motion and supervision: gantry rotation and tilt, table height and travel, two collimator blades, filter wheel | One CANopen segment (1 Mbit/s) per axis controller: a master, a drive and N sensor nodes as behaviour models | `ct-scanner.yaml`: a system file, one `blocks/axis.yaml` per axis (see docs/SYSTEM_WORKBENCH.md) |
| Detector: rings of data-acquisition modules | Each module is an LP-MSPM0C1104 running the real [`mspm0c1104-uartnet`](../firmware/mspm0c1104-uartnet) firmware in Renode; a ring is one multi-drop UART line whose first node polls the rest | `detector-ring-N.yaml` |

The two sides run as separate processes and do not exchange data: the test is about load, not about imaging.

## Generate and run

```bash
python generate.py                                  # default: 56 CAN nodes, 2 rings of 32 MCUs
python generate.py --sensors 60 --modules 62 --rings 4
python -m embeddyn mechatronics run examples/mechatronics/ct-scanner/ct-scanner.yaml          # from the repository root
python -m embeddyn.mechatronics.uartnet run examples/mechatronics/ct-scanner/detector-ring-1.yaml --seconds 1
```

`generate.py` writes `ct-scanner.yaml` as a system file too (over this one, without its comments; `--out` writes
elsewhere). Opened in the Lab, `ct-scanner.yaml` shows its axes as a tree in the project panel. The rings need Renode and the built firmware, as in the
[UART network guide](../../../docs/guides/uart-network.md).

## Stress test

```bash
python stress.py                        # five built-in levels, results in stress-results.md and .json
python stress.py --levels 1,2
python stress.py --custom 124,124,8,1   # sensors per segment, modules per ring, rings, servers per ring
```

Each level starts the CAN side and every ring at the same time and measures wall time, CPU time and peak memory
per process tree. A level passes when every CAN node is operational and none is lost, and every detector module
was heard with no bad frames and no missing answers.

| Level | CAN nodes | Emulated MCUs |
|---|---:|---:|
| 1 | 56 | 16 |
| 2 | 154 | 64 |
| 3 | 434 | 248 |
| 4 | 882 | 496 |
| 5 | 882 | 992 |

Measured results: [stress-results.md](stress-results.md).

## What the first run showed

Host with 12 hardware threads and 31 GB of memory; 3 virtual seconds on the CAN side, 0.5 s per ring. All five
levels passed.

- **The largest level works.** 882 CAN nodes and 992 emulated MCUs ran together in 5.5 minutes with 9.5 GB of
  memory at the peak. No node was lost and no frame was bad.
- **The CAN side is the slow part, and it uses one thread.** At 882 nodes it runs about 93 times slower than real
  time alone (111 times with eight rings beside it), and its CPU time equals its wall time. The behaviour models
  all step in one Python process, so more cores do not help it.
- **The rings scale across processes until the cores run out.** Four rings of 124 MCUs take 69 s each; eight take
  128 s each on 12 threads. A ring costs about 1.2 GB.
- **A full CANopen segment needs more than one second to boot.** With 124 nodes behind one master, the SDO
  configuration (three transfers per node, one at a time) is not finished after 1 virtual second, so no node is
  operational yet. With 3 s all of them are. Use `--can-seconds 3` or more for large segments.
