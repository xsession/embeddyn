"""3-D printing: models on a plate, sliced by OrcaSlicer, and the G-code looked at and sent to a printer.

OrcaSlicer (AGPL-3.0) is a program of its own: it is fetched from its makers and started as a process, never linked or copied in here.
What the Lab adds: fetching it (engine.py), its printer, process and filament profiles (profiles.py), its settings with their names and
limits (options.py), models (meshes.py), the plate as a 3MF project (project.py), the run (job.py), the toolpaths (toolpaths.py) and
the way to the printer (printers.py)."""
