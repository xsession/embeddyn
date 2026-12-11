# Dummy CT scanner: load test results

Host: 12 hardware threads, 31 GB memory.

| Level | CAN nodes | Emulated MCUs (rings) | Wall time | CPU time | Peak memory | CAN side: times slower than real time | Rings: times slower | CAN frames | UART frames | Result |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 1 | 56 | 16 (1 x 16) | 19.9 s | 44.5 s | 718 MB | 6.6 | 21.6 | 22218 | 497 | passed |
| 2 | 154 | 64 (2 x 32) | 44.4 s | 126.2 s | 1444 MB | 14.8 | 37.3 | 37450 | 996 | passed |
| 3 | 434 | 248 (4 x 62) | 134.1 s | 448.0 s | 3649 MB | 44.7 | 84.4 | 78449 | 1996 | passed |
| 4 | 882 | 496 (4 x 124) | 279.0 s | 877.5 s | 4804 MB | 93.0 | 139.4 | 127351 | 1996 | passed |
| 5 | 882 | 992 (8 x 124) | 332.5 s | 1598.6 s | 9468 MB | 110.8 | 257.0 | 127351 | 3992 | passed |

Virtual time per level: 3.0 s on the CAN side, 0.5 s per ring. Wall time includes starting every process and loading the firmware. Peak memory is the sum over the processes of the largest one in each tree.
