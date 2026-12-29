# Disc

An emulated CD, DVD and Blu-ray writer. It burns your files, shows what the laser leaves on the disc, reads it back through
scratches, and lends its drive to programs, virtual machines and your desktop.

| | |
|---|---|
| **Open it** | the button with the disc in the **RUN** group of the activity bar |
| **Needs** | nothing. A compiler (gcc) once, to start programs with the drive on Linux |
| **Also** | `embeddyn mechatronics disc`, the tool `disc` of the AI assistants, the part `disc_mechanism` for your own drive firmware |

![A burnt DVD at 20 µm: the end of the empty groove on the left, the marks of the files on the right](../images/lab/disc-marks.png)

## Burn your first disc

1. Press **New disc**, choose a kind, for example *CD-R 700 MB*, and press **Create**.
2. On the right, set **Write** to *files* and choose a file or a folder.
3. Press **Burn**. The drive spins up, tries laser powers in the calibration area, writes the lead-in, and then your files.
4. Open **Quality** and measure: jitter and corrected errors from the middle to the rim. *Lost* must be 0.

**Time goes** lets the burn run faster than a real one. Under **Drive and computer** you can make it hard for the drive: a
slow computer, a small buffer, no buffer protection, a wrong laser power. A write-once disc that fails is spoilt, as a real one.

## Zoom in to see what is written

Turn the mouse wheel over the disc. It zooms at the mouse; drag to move. **Marks** goes straight to the written marks, and
**Whole disc** goes back. In **Damage**, where the left button draws scratches, move with the middle button.

| At | you see |
|---|---|
| the whole disc | the written rings, scratches, the laser while it burns |
| 50 µm to 1 mm | a drawn grain that stands for the marks: they are smaller than the dots of the screen |
| 5 to 20 µm | the real marks of your data. A wide view fills in from the middle within seconds |
| 1 to 2 µm | each mark with its length in channel bits, *3T* to *11T* on a CD, and the size of the reading light |

Click on a track to open its sector in **Bytes**: which file it belongs to, and its contents.

![Marks with their lengths, and the bytes of the track that was clicked](../images/lab/disc-bytes.png)

## Put it into your computer

Press **Put it into the drive**. On Linux the disc comes up on the desktop as a real one does: the file browser opens, and
the disc stands under its devices. No password is needed.

- **Eject** takes the disc out. The drive stays connected, empty, as when you press the button of a real one.
- **Disconnect** takes the whole drive away: off the desktop, and away from programs, virtual machines and other computers.

- The files are read-only, and they are shown as they were sent to the drive: scratches do not count there. To read through
  scratches, use **Contents**, or a program with the drive.
- An empty disc has no files, so nothing comes up until something is burnt.
- While a program uses a file of the disc, or writes on it, the Lab names it and asks before it goes on.
- To see the files without the drive, press **Show in the file browser** in **Contents**.

## Give the whole system the drive

Put a disc in, open **Connect** and press **Connect to this system**. Linux asks for the administrator's password, and then treats the
drive as a USB drive that was just plugged in: it gets a name of its own, for example `/dev/sr2`, `ls /dev` lists it, and every
program can read and burn with it. The page shows the name. The button is also in the bar at the top. **Eject** and **Disconnect** need no password; after **Disconnect** the name
is gone. Nothing has to be installed.

What any program writes on the disc appears on the page by itself: the new track, the files and the darker ring.

Files that you add to a disc later become a new session, which lists the earlier files too, as on a real disc. A system shows the last
session only.

## Empty a disc

Two buttons in the bar at the top empty the disc that is selected, also while it is in the drive:

- **Erase** deletes everything on it. Scratches and wear stay.
- **Reset** also takes scratches and wear away: the disc is like a new, empty one.

This works with every kind of disc. A real CD-R, DVD-R, DVD+R or BD-R can be written only once, and the Lab says so before it goes on.
If a program still uses files of the disc, the Lab asks first. In a terminal, use `--erase` and `--reset`.

## Connect a program

While a disc is in the drive, **Connect** offers these ways:

| Way | What it is for | Tried |
|---|---|---|
| **A program** | the Lab starts any program of this computer, which finds the drive at `/dev/sr9`. Only that program sees this name: `ls /dev` in a terminal does not list it, and other names, such as `/dev/sr3`, are other drives | CDs: `wodim`. DVDs and Blu-rays: `growisofs`, `dvd+rw-mediainfo`. All of them: `isoinfo`, `dd`. The page offers those that suit the disc |
| **wodim, cdrecord** | they reach the drive as one of another computer | burning and reading back |
| **A virtual machine** | QEMU, as a reader or as the whole writer | a machine that starts from a burnt disc |
| **Windows** | the iSCSI Initiator, built into Windows | not yet with a real Windows |
| **A whole Linux system** | all programs see a drive `/dev/sr…`. Needs the package open-iscsi and the administrator's password | not yet |

*A program* works without rights: a small library stands between the program and the system. The computer's own optical drives
are out of the program's reach. It does not work for programs that run as another user or are linked statically, and programs
that look for drives in `/sys`, as many with windows do, may not find it. Those need one of the last two ways.

To let another computer use the drive, choose its network under **Reachable from** before you put the disc in. Only private
and VPN addresses are offered, and a password of 12 to 16 characters is required.

## Damage it

In **Damage**, draw a scratch, set a fingerprint or a spot, and press **Measure the damage**. A scratch from the middle to the
rim harms little, because the error correction spreads the data along the track. One along the track harms most. **Polish the
disc** takes all of it away.

## From the command line

```bash
embeddyn mechatronics disc backup --new dvd-r --burn ~/Documents --check
```

```bash
embeddyn mechatronics disc backup --with "isoinfo -d -i /dev/sr9"
```

`--drive` offers the drive until Ctrl+C. Discs lie in `~/.local/share/embeddyn/discs`; `EMBEDDYN_DISCS_DIR` moves them.

## Write your own drive firmware

`examples/mechatronics/disc-writer` is a writer whose firmware runs in Renode on an STM32F405: it focuses, follows the track,
calibrates the laser, and burns while the computer sends data. Its mechanics are the part `disc_mechanism`: motor, sled, lens,
laser and disc.

## How true it is

**Worked out:** sectors, scrambling, error correction and channel code of each format, in both directions; the heat of the
moving laser and the length of each mark; the blur of the lens; the detector and the decoding. What is read back comes through all
of it wherever something lies in the light's way.

**Assumed:** how the recording layers answer to heat, and their noise, are typical values, not those of a brand.

**Different from the standards:**

- The DVD code follows the rules of 8/16 modulation, but numbers its code words in its own way.
- On Blu-ray, the places of the burst indicators follow a rule of this program, and the run-in of a cluster is left empty.
- So these marks cannot be compared one by one with those of a real disc. The files and the commands of the drive can.
- CDs are written track at once or in packets. Disc at once and audio tracks are not supported.
