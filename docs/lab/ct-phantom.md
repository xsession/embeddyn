# Is the CT realistic?

A picture can look right and still be wrong. So the CT's image calculation was given the raw data of a **real scanner**, and the simulated scanner now takes the
same test that real ones must pass: the accreditation phantom of the American College of Radiology (ACR).

| | |
|---|---|
| **Example** | **Open ▾ › Complete projects**: `ct-phantom.yaml` |
| **Needs** | the same as the [CT scanner](ct.md). The download below is only for the comparison with real data |
| **Time** | the scan and its test: about 15 minutes on a busy computer |

!!! warning "Not for diagnosis"
    Neither the simulated images nor those calculated here from real raw data.

![The phantom from the raw data of a real scanner: materials with two wire ramps, rods of low contrast, and the bar patterns](../images/lab/ct-phantom-real.png)

## Test the simulated scanner

1. Open `ct-phantom.yaml` and press **Run**. The scan starts by itself.
2. When it is over, **Phantom test** shows each value, its limit, and what a real scanner had.
3. Its detector is an arc of 30 real modules, X-Tile HS. [Build your own](detectors.md).
4. Change current, voltage or pitch, or break something, and press **Start a scan**.

![The phantom test's card: values, limits and the real scanner beside them](../images/lab/ct-phantom-test.png)

In our run all seven limits hold: water 0.4 HU, acrylic 123.7, bone 902, air −997, polyethylene −84.8, edge against middle 0.3, contrast to noise 1.73.

Low contrast is judged in a second image with the soft filter `smooth`, as a clinic does for the abdomen; the card calculates it by itself, which takes one to two minutes.
In the image with the filter `standard` it would be 0.89, and 0.71 for the real scanner: too little for both.

The phantom lies on a narrow holder. The first try, on the wide table of the patient, failed three more limits: the table reached out of the 276 mm that 30 modules see.

| Try | Line that notices it |
|---|---|
| Current 100 mA instead of 400 | contrast to noise, noise |
| Error of the voltage +10 % | polyethylene, acrylic or bone; water |
| One weak channel | noise; you see the ring in the **Image** |

## What came out

The same calculation, once with the real scanner's raw data and once with its **twin**: our drawn phantom on the real scanner's path, with the real scanner's number of photons. Slices of 1 mm; for contrast to noise, 5 mm together (on the card above 4 mm). All of it with the filter `standard`.

| | Limit | Real scanner | Twin |
|---|---|---|---|
| Polyethylene (HU) | −107 … −84 | −83.6 | −84.9 |
| Water (HU) | −7 … 7 | −0.3 | 0.2 |
| Acrylic (HU) | 110 … 135 | 118.0 | 123.5 |
| Bone (HU) | 850 … 970 | 854 | 903 |
| Air (HU) | −1005 … −970 | −978 | −997 |
| Edge against middle (HU) | up to 5 | 0.4 | −0.1 |
| Contrast to noise, not in the soft filter that the limit is meant for | | 0.77 | 0.92 |
| Noise (HU) | | 15.0 | 13.5 |
| Grain of the noise (line pairs per cm) | | 4.1 | 4.2 |
| Half the contrast is left at (line pairs per cm) | | 4.0 | 4.8 |
| A tenth is left at (line pairs per cm) | | 7.0 | 7.2 |
| Finest bars seen, standard filter (line pairs per cm) | | 7 | 7 |

- The twin is a little too good: 10 % less noise, sharper, and bone and air are further apart. It has no scattered X-rays, no table, and a detector without crosstalk and afterglow (the Lab's CT has these two, but no scattered X-rays either); that they explain the whole difference is likely, but not shown.
- The bone rod's exact make-up is not published, so its number is our choice.
- Even the real scanner misses one limit here: polyethylene is 0.4 HU off. Its contrast to noise holds with the soft filter: 1.24.
- The calculation is not to blame for a deviation: exact rays of a drawn phantom on the same path come back within 0.3 HU.
- At the same current our X-ray tube gives 1.5 times the photons of the real one. The example therefore uses 0.65 of it; the twin used the real numbers.

## Calculate the real scan yourself

1. Get the phantom scan from [The Cancer Imaging Archive](https://doi.org/10.7937/9npb-2637) (one series, 1.3 GB as a .zip, CC BY 4.0).
2. Make an image of a part of it, and test it. The whole phantom takes about 25 minutes, the 20 mm here about 4:

```bash
python -m embeddyn.mechatronics.imaging.realct phantom.zip my-image --from -240 --to -220 --thick 2
```

```bash
python -m embeddyn.mechatronics.imaging.phantomtest my-image --picture report.png
```

Other scans in this format (DICOM-CT-PD) work too if the detector is a cylinder, also with a focal spot that jumps to and fro.

## What this does not prove

- **No comparison with the maker's own images:** the archive has none of this phantom, only the raw data.
- The raw data was corrected before it was published. So our tables for dark current, gain and hardening are not tested by it.
- One phantom, one scanner, one protocol. The simulated machine has the public geometry of another scanner.
- The ACR judges images with the clinic's own filter. Ours is our `standard` one, so this is not an accreditation.

Real data: C. McCollough and others, *Low Dose CT Image and Projection Data*, The Cancer Imaging Archive, 2020, [doi.org/10.7937/9npb-2637](https://doi.org/10.7937/9npb-2637), CC BY 4.0;
the pictures here were calculated from it. Limits: ACR, [Phantom Testing: CT](https://accreditationsupport.acr.org/support/solutions/articles/11000056197-phantom-testing-ct-revised-11-9-2022-).
