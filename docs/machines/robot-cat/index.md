# The robot cat

A cat of 1.4 kg on twelve MG996R servos and one MG90S, with a camera in its head. It walks to a red ball and stops in front of it.

<figure class="video" markdown="span">
<video id="vid-cat" controls preload="metadata" poster="../video/robot-cat-poster.jpg">
<source src="../video/robot-cat.mp4" type="video/mp4">
<track kind="subtitles" srclang="en" label="English" src="../video/robot-cat.vtt">
</video>
<figcaption>32 s · 2.5 MB · no sound · <a href="../video/robot-cat.mp4" download>MP4</a></figcaption>
</figure>

<div class="video-chapters" data-video="vid-cat" markdown>

| Time | What you see |
|---|---|
| [0:00](#){ data-seek="0.0" } | Thirteen hobby servos, 20 cables, one battery |
| [0:03](#){ data-seek="3.1" } | It trots: MuJoCo works out joints, weight and floor |
| [0:06](#){ data-seek="6.1" } | Its cables bend with every step, and age |
| [0:08](#){ data-seek="8.6" } | An emulated STM32H747 gets the picture of the camera in its head |
| [0:12](#){ data-seek="12.1" } | Its program finds the red ball and steers the cat to it |
| [0:14](#){ data-seek="14.9" } | The ball is moved by hand, with a slider … |
| [0:16](#){ data-seek="16.9" } | … and the cat turns after it |
| [0:20](#){ data-seek="20.5" } | Further away: it walks on |
| [0:27](#){ data-seek="27.7" } | Close enough: it stops in front of the ball |

</div>

## Try it

1. Build the program of its eye once: `make -C examples/mechatronics/firmware/cat-eye-h747` (needs `arm-none-eabi-gcc`).
2. **＋ Add component… › System › Servo cat that follows a ball**, **Add to the schematic**, **3-D view**, **Run**.
3. Drag the slider **ball_side** in the **Instruments** page. The cat turns after the ball. **ball_far** puts it nearer or further away.
4. Look at the other instruments: what the camera sees, what the program made of it, the ToF camera, the lidar, the microphone.
5. **● Record** on the Camera writes an MP4, **Stream** gives an address for a browser, VLC or OpenCV.

To walk it yourself, take **Servo cat with cables**: its sliders are **go** and **turn**.

## What happens inside

```mermaid
flowchart LR
  W[Room with the ball<br/>MuJoCo] -- "camera, 10 pictures/s" --> E[STM32H747 in Renode<br/>finds the red ball]
  E -- "go, turn" --> G[Gait<br/>a trot of 2 steps/s]
  G -- "13 angles" --> S[Servos and legs<br/>MuJoCo]
  S -- "body moves" --> W
  S -- "every bend" --> C[Life of 20 cables]
```

- **The program gets real bytes.** The picture comes as from an OV2640 (RGB565, 160 x 120) over the chip's camera interface
  and its DMA. The source is `examples/mechatronics/firmware/cat-eye-h747/main.c`.
- **The floor holds it.** Weight, friction and the force of every servo decide whether a step works.
- **The cables bend with the joints.** Servo leads, foot switches, the camera's flat cable and the supply are drawn wire by wire.

## Break a cable

1. Place **Servo cat with cables** and select it.
2. Set **hip_free** to 79 mm (5 mm shorter) and **ageing** to 5000.
3. Press **Run**. Within seconds the leads over the hips crack, turn red, and the legs go limp.

With 84 mm they last. How the life is worked out, and how sure that is, stands in
[Cables over the joints](../../lab/builder.md#cables-over-the-joints).

![The mechanism editor with the cables of the cat](../../images/lab-mechanism-cables.png)

To lay them by hand, put the cat on RouteCore's 3-D bench: [The cables of a machine by hand](../../lab/harness.md#the-cables-of-a-machine-by-hand).

## Limits

- It trots on a flat floor. Stairs, slopes and getting up after a fall are not there.
- It finds the ball by its colour. Another red thing in the room would lead it astray.
- The camera has no blur and no noise; a real OV2640 also wants its table of registers first.
- The life of a cable is an estimate, often within a factor of 100. Use it to compare two ways to lay one.
