"""From a scanner's motion to its image.

A scanner is emulated in two halves that meet in one place, the machine log (:mod:`machinelog`):

* the firmware, the drives and the mechanics run in the co-simulation and say, for every view, where the detector *was* and
  where the controller *believes* it was;
* the picture is calculated from that: the raw data with the true geometry (:mod:`projector`), the image with the reported
  one (:mod:`reconstruct`). A fault of the controller is then seen in the image as on a real scanner.

Raw data does not go over the signals, which are single numbers once a step: it goes into files (:mod:`blocks`), and only a
short event with the place and the check sum of each block is published. ``gammacamera`` is the part for a project.
"""
