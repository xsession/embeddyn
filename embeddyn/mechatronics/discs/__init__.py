"""Optical discs and the drive that writes them: CD, DVD and Blu-ray from the laser pulse to the file.

=============  ==========================================================================================
``media``      the kinds of disc: light, groove, capacity, what their layer likes
``rs``         Reed-Solomon codes, many words at once
``cd`` ``dvd`` ``bd``   sectors, error correction and channel code of each format, in both directions
``channel``    marks by heat, reading by light: laser, write strategy, lens, equalizer, detector
``disc``       one disc: what is on it, how it was written, its scratches; kept as a file
``drive``      motor, servos, power calibration, buffer, burning, reading, quality scans
``iso``        files as an image (ISO 9660 with Joliet), and back
``mmc``        the drive as a computer sees it: the commands of burning programs
``iscsi``      that drive over the network, for the burning programs of this or another computer
``closeup``    the marks of a small window of the disc, for looking at them
``connect``    ways to give the drive to a program (with ``shim/drive.c`` and ``rscsi``)
``usb``        the drive as a USB drive of this system, for every program (with ``attach.py``)
``show``       the files of a disc on the desktop of this computer
``plant``      the mechanics and optics as a plant of a project, for drive firmware in Renode
=============  ==========================================================================================

Discs are kept in one folder: ``<name>.json`` and ``<name>.img``, which takes only the room of what was written (:func:`disc.folder`).
"""
