# Floppy

An emulated floppy drive. Its floppies hold real tracks: you can put files on them, look at the magnetised spots, harm them with
a magnet, and use the drive on your desktop, in programs and in virtual machines.

| | |
|---|---|
| **Open it** | the button with the floppy in the **RUN** group of the activity bar |
| **Needs** | nothing. A compiler (gcc) once, to start programs with the drive on Linux |
| **Also** | `embeddyn mechatronics floppy`, the tool `floppy` of the AI assistants |

![A file on a floppy: its bytes below, and the same bytes in the magnetisation of the track above](../images/lab/floppy-spots.png)

## Make a floppy

Press **New floppy** and choose a kind: 3½" with 720 kB, 1.44 MB or 2.88 MB, or 5¼" with 360 kB or 1.2 MB. Or press **From an
image…** and choose a file such as `.img` or `.ima`. In **Files** you add files and folders, copy them back, and save the whole
floppy as an image.

## Put it into your computer

Press **Put it into the drive**. On Linux the floppy comes up on the desktop, as a real one does, without a password. You can copy
files to it and delete them there: the drive writes each change onto the tracks.

- **Eject** takes the floppy out. The drive stays connected, empty, as when you press the button of a real one.
- **Disconnect** takes the whole drive away: off the desktop, and away from programs and virtual machines.

While a program uses a file on the floppy, both name that program and ask before they go on.

The system may stamp files it writes with the time of UTC, as floppies do not say which time zone they mean.

If a sector of the floppy cannot be written, **Connect** says so. The program that copied the file does not hear of it, as with a
real drive whose writing the system does later.

## Empty a floppy

Two buttons in the bar at the top empty the floppy that is selected, also while it is in the drive:

- **Erase** deletes all files and formats the floppy anew. Damage stays. A write-protected floppy is refused.
- **Reset** also takes the damage and the write protection away: the floppy is like a new, formatted one.

## Give the whole system the drive

In **Connect**, press **Connect to this system**. Linux asks for the administrator's password and then has a USB floppy drive more. Such
drives are called `/dev/sd…` on Linux, not `/dev/fd0`; the page shows the name. While the system has the floppy, change its files
in the file browser or with programs: the page does not add, delete or format then. **Disconnect** needs no password.

## Zoom in to see what is written

Turn the mouse wheel over the disk. It zooms at the mouse; drag to move. **Magnetisation** goes straight to the spots.

| At | you see |
|---|---|
| the whole disk | which sectors hold files, the table of files, nothing, or cannot be read |
| below 1 mm | the tracks, with the spots in two colours, one for each direction of the field |
| about 50 µm | the bytes, written over the spots that hold them |

Click on a track to open its sector in **Bytes**. **Show** beside a file goes to the place where it begins.

## Test and harm it

- **Test** reads every track as the head does and shows which sectors are lost.
- **Signal** shows the wave that the head sees, and the times between its pulses. Where the three heaps touch, data are lost.
- **Damage** puts a magnet, dirt or a scratch on the disk. A magnet harms only what is written: formatting repairs it. Dirt and
  scratches stay.
- On the right, let the motor run too fast or the head stand beside the track. What such a drive writes, a good one may not read.

## Connect a program

While a floppy is in the drive, **Connect** offers:

| Way | What it is for | Tried |
|---|---|---|
| **A program** | the Lab starts any program of this computer, which finds the drive at `/dev/fd0`. Only that program sees this name: `ls /dev` in a terminal does not list it | `mkfs.fat`, `fsck.fat`, `dd`, `file`, `fdisk`; reading, writing and formatting tracks, and raw commands to the controller |
| **A virtual machine** | QEMU, as drive A: | a machine that starts from the floppy, reads and writes it |

*A program* does not work for programs that run as another user or are linked statically. The drive is reachable from this computer
only.

## From the command line

```bash
embeddyn mechatronics floppy letters --new 3.5-hd --add ~/Documents/letters --check
```

```bash
embeddyn mechatronics floppy letters --with "fsck.fat -v -n /dev/fd0"
```

`--drive` puts it into the drive until Ctrl+C. Floppies lie in `~/.local/share/embeddyn/floppies`; `EMBEDDYN_FLOPPIES_DIR` moves them.

## How true it is

**Worked out:** the track format of the PC with its gaps, address marks and check sums; the places of the spots; the pulses of the head,
which push each other aside where they lie close; the write precompensation against that; and a data separator that follows the speed of
the disk. Where neither damage nor a wrong setting can touch a track, it is taken as written, which gives the same data sooner.

**Assumed:** the width of a pulse, the noise, and the reach of a magnet are typical values, not those of a brand.

**Not there:** the older FM format, copy protections with unusual sectors, formats of computers other than the PC, and firmware for a
drive of your own.
