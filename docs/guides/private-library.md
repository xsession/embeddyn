# A private library for your company's boards

Boards and designs that are not public belong in a place of their own. A **library** is a folder outside embeddyn, as a rule a
private git repository, that holds them. embeddyn only remembers where it is: nothing of it is copied into embeddyn, and a
library inside an embeddyn checkout is refused, so a private board cannot end up in embeddyn's repository.

```text
acme-boards/
  embeddyn-library.yaml     its name and id
  boards/<id>/              a board: board.yaml, photo, firmware
  parts/                    parts made in the component builder
  designs/                  Lab projects
  models/*.cs               Renode models of your own chips and sensors
  platforms/*.repl          Renode platforms of microcontrollers Renode does not have
```

## Make one

In the Lab: **＋ Add component…**, **Board**, *Private libraries*: enter a folder and a name, **Make a new one**. Or

```bash
embeddyn mechatronics library new ~/acme-boards --name "Acme boards" --default
```

`--default` (☆ in the Lab) saves new boards and parts there from now on. Without it, choose the library where the board editor and the
component builder ask *Keep it in*, or with `--library acme-boards` on `board new`, `board import` and `board fetch`. The Lab's
*Save as…* proposes the `designs/` folder of the default library, and **Open** lists the designs of every library.

## Put in what you have

```bash
embeddyn mechatronics library put pump_control --library acme-boards
```

copies a board, a part of the component builder, or a Lab project (`library put bench.yaml`). A project brings the boards, parts and
firmware it uses, and its paths are changed to the copies, so that the library is complete in itself.

## Share it

The folder is an ordinary git repository (`--no-git` leaves that out). Commit and push it to your company's server as you are used to;
embeddyn never pushes it. The Renode scripts embeddyn makes from `board.yaml` hold paths of your computer and are in `.gitignore`:
each computer makes its own. A colleague then runs

```bash
embeddyn mechatronics library add git@git.acme.example:hardware/acme-boards.git
```

with the git access they have, and `library update` gets later changes (fast-forward only: nothing of theirs is overwritten).
A folder on a network drive works too: `library add /mnt/hardware/acme-boards`. `library remove` only makes embeddyn forget it.

```bash
embeddyn mechatronics library check acme-boards --run
```

loads every board in Renode and names what would not work on another computer: files outside the library, missing firmware, home
folder paths, two boards of one id. It ends with 1 on an error, so it can run in the library's own CI, where
`$EMBEDDYN_LIBRARIES` names the folders instead of `library add`.

## Your own chips and sensors

A `.cs` file in `models/` is a Renode model. A board that uses its class gets it compiled in by itself:

```yaml
- {id: gauge, kind: sensor, model: Sensors.AcmeGauge, pins: {bus: i2c1}, address: "0x40",
   inputs: {level: [Level, "%", 50, 0, 100]}}
```

with `public class AcmeGauge : II2CPeripheral` in the namespace `Antmicro.Renode.Peripherals.Sensors`. `include: [helper.cs]` in
`board.yaml` adds files that are not named by a part.

A `.repl` in `platforms/` is a microcontroller: `platforms/acme9000.repl` is found when a board says `mcu: ACME9000`, and is in the
editor's list. It can start from one Renode has: `using "platforms/cpus/st/stm32f405.repl"`.

## What stays private, and what does not

The library, its boards and its designs stay on your computers. Fetching datasheets asks the chip makers' sites for the **chips** on a
board, never for the board itself. Two things are yours to look after: the repository you push the library to has to be a private one,
and a project saved inside an embeddyn checkout, with a private board in it, is not in the library.
