"""Floppy disks and their drive, from the magnetised spot to the file.

=============  ==========================================================================================
``media``      the kinds of disk: tracks, density, geometry, what their layer does to a pulse
``mfm``        the track format of the PC: gaps, address marks, check sums, in both directions
``disk``       one disk: the cells of every track, how they were written, dirt and magnets; kept as a file
``drive``      motor, head, amplifier and data separator; reading, writing, formatting, a close look
``fat``        the FAT12 file system
``serve``      the drive for programs (by discs/shim) and for virtual machines (NBD), and on the desktop
=============  ==========================================================================================

Disks are kept in one folder: ``<name>.json`` and ``<name>.trk``, the cells of its tracks (:func:`disk.folder`).
"""
