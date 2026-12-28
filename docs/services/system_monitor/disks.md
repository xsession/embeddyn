# Disks

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/system_monitor/docs/disks.md. Do not edit here. -->
!!! info "This page belongs to System Monitor"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/disks.md`](https://github.com/xsession/system_monitor/blob/6d21fcc963a1aa6522b773d45250c514a715c13d/docs/disks.md). To change it, change it there.


The Disks page answers three questions: what takes the space, what makes it grow, and can the drive still be read everywhere. It never changes or deletes a file.

## What takes the space

Press **Scan** beside a drive, or enter any folder. The result is shown as a map and as a list:

- Each box on the **map** is a folder or file, as large as its share of the space. Click a folder to go into it, and use the path above the map to go back.
- The **list** shows the folders and files in the open folder, the largest first. The biggest files anywhere below it follow underneath.
- **Colour** switches the map between the kind of file and growth.

A scan covers one drive. Drives mounted inside it are left out and named below the list. Links are not followed. Files under 1 MiB are added up rather than listed.

A scan usually takes seconds to minutes. An NTFS drive on Linux may need hours if it holds millions of files, because the `ntfs-3g` driver answers one request at a time. Other programs that use the drive get slower meanwhile. Scan only the folder you are interested in, and leave **daily** off for the whole drive.

Folders of other users and of the system can only be read with administrator rights. The page says how many were left out.

!!! note
    On Windows, compressed files count with their full length, and a file with several names counts once per name, which makes `C:\Windows\WinSxS` look larger than it is.

## What grows

Growth is the difference between two scans, so it shows from the second scan on. Tick **daily** beside a drive to have it scanned once a day in the background while the monitor runs. On Linux, this scan waits whenever something else needs the drive or the processor.

The **Growth** panel lists where the change happened. The places do not overlap: if a folder is listed along with one inside it, its figure leaves out the inner one. At first, the comparison is with the scan closest to a week before. Choose another one under **since**.

The table of drives shows how fast each drive fills up and when it will be full. This comes from the [history](https://github.com/xsession/system_monitor/blob/6d21fcc963a1aa6522b773d45250c514a715c13d/docs/graphs.md#history) of free space, needs no scan, and appears after a day. The date appears after a week.

For each scan, the monitor keeps the size of the 5000 largest folders: every scan of the last two days, then one a day for a month, then one a week for two years. A folder that was too small to be kept before is marked **new**. These files hold folder names and are in `disk-usage` in the [data folder](settings.md#data-folder). With `history_days = 0`, nothing is kept.

## Bad sectors

A bad sector is a place on the drive that can no longer be read. The check reads the drive from the first to the last byte and marks:

| Colour | Meaning |
| --- | --- |
| Green | Read without trouble |
| Yellow | One block of 1 MiB took more than half a second. The drive may have tried several times, or another program kept it busy |
| Red | Cannot be read. Back up now and replace the drive |

**Quick check** reads samples from all over the drive and takes a minute or so. It finds larger damage and slow areas, but easily misses single sectors. **Check whole drive** finds them all. An SSD takes up to an hour per terabyte, a hard disk two to three hours.

The check only reads, so your data is safe and you can keep working. Below the map, a chart shows the reading speed along the drive. Hard disks get slower towards the end, which is normal.

Reading a whole drive needs administrator rights:

| System | How |
| --- | --- |
| Linux | The system asks for your password in its own window. The dashboard never sees it. If no window appears, or you use the dashboard from another device, run `sudo system-monitor surface /dev/sda` |
| Windows | Start System Monitor as administrator |
| macOS | `sudo system-monitor surface /dev/rdisk0` |

The last result of each drive is kept. If it found unreadable places, the [Health](health.md) page warns too.

What a drive counts itself, such as sectors it has replaced, is on the Health page. The two add to each other: the drive's counters show damage it has met, and the check finds damage in places that nobody has read for years.

## From the command line

```sh
system-monitor space /home
system-monitor surface
system-monitor surface /dev/sda --quick
```

`space` scans and also shows what changed since an earlier scan. `surface` without a drive lists the drives. It ends with 0 only if everything could be read, so scripts can use it.
