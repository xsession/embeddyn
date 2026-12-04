# mspm0c1104-uartnet: 124 MSPM0C1104 nodes on one UART line, one firmware

All nodes run `build/lp_mspm0c1104.elf` in one Renode emulation, their UART0 (PA17/PA18, 115200 8N1) on a shared
multi-drop line. Node 1 polls nodes 2..124; each answers with its status; after every round the master broadcasts
a summary. Guide: [docs/guides/uart-network.md](../../../../docs/guides/uart-network.md).

| File | What it is |
|---|---|
| `main.c` | the node firmware: address from the configuration word at 0x3FF8, interrupt-driven RX, WFI sleep |
| `uartnet.yaml` | the network: board, 124 nodes, the firmware, build command, node id word, quantum |
| `lab.yaml` | the network in the Lab: Analyzer rows for every frame, two nodes' LED1 as signals |
| `.vscode/tasks.json` | `network: run`, `network: deploy` (default build task, Ctrl+Shift+B), monitor, stop |
| `pin_config.*`, `ti_msp_dl_config.*`, `*.syscfg`, `*.zpinproj` | setup from the pin configurator (LED1, S1, UART0) |

```bash
cp env.sh.example env.sh   # or: python -m embeddyn.mechatronics.devboards setup lp_mspm0c1104 . --elf build/lp_mspm0c1104.elf
python -m embeddyn.mechatronics.uartnet run uartnet.yaml       # terminal 1: start, a status line per second
python -m embeddyn.mechatronics.uartnet deploy uartnet.yaml    # terminal 2, after each change: build + every node
python -m embeddyn.mechatronics.uartnet monitor uartnet.yaml --all   # every frame, decoded
```

Change `FW_VERSION` in `main.c` and deploy: the status line shows `firmware v2` for all 124 nodes.
