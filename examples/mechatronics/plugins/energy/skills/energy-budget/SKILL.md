---
name: energy-budget
description: Work out what a machine consumes and how long its battery lasts. Use for "how much energy", "which part draws the most", "battery life".
---

# Energy and battery life

1. Run the project, long enough to hold one whole cycle of its work (`run`). Its status must be `done`.
2. Call `energy_of_run`. It lists every signal in W with its energy, average and peak.
3. A part that draws power but is not in the list has no signal in W: place a `energy_powermeter` and wire its voltage and current.
4. Signals can contain each other: input power includes the losses. Do not add them up.
5. Report the average power, the largest consumer and the battery life, and say how long the run was.
