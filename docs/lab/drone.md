# Drone

Learn to fly an FPV drone, race it, draw tracks, build drones, and let your own firmware or a learning program fly them.
It covers the ground of simulators such as Liftoff, with everything open: the physics, the flight controller and the tracks.

| | |
|---|---|
| **Open it** | the button with the four propellers in the **RUN** group of the activity bar |
| **Needs** | nothing. A gamepad or a radio transmitter with USB makes it real practice |
| **Also** | `embeddyn mechatronics drone`, the tool `drone` of the AI assistants, `DroneEnv` for Python |

![A race through the camera of the drone, with the next gate in green](../images/lab/drone-race.png)

## Your first five minutes

1. In **School**, press **Fly** on the first lesson. Press **Space** to arm, hold **W** to climb, let go at 2 m and wait.
   Hold **S** to come down.
2. Go on with **Next**. The first three lessons fly in *angle* mode, where the drone levels itself.
3. In **Race**, choose **First laps** and set **Rival** to *autopilot, easy*: it flies along as a pale ghost.
4. Set **Pilot** to *autopilot* to watch a lap through its camera first.

| Key | What it does |
|---|---|
| **Space** | arm or disarm the motors |
| **W** **S** | climb and sink. Without a key it holds its height |
| **A** **D** | turn the nose |
| **arrows** | tilt: forward, back, to the sides |
| **R** | back to the start |
| **M** | flight mode: angle, horizon, acro |
| **V** | camera: from the drone, behind it, from the ground |
| **Esc** | pause |

## Fly with a radio or a gamepad

Plug it in with USB and move a stick; the browser shows a controller only after that. A radio with EdgeTX or OpenTX asks
what it should be: choose **USB Joystick (HID)**. In **Controller** you see the sticks as they arrive.

- **Set** beside a stick or a switch: move it, and it is learnt with its direction.
- **Measure the travel**: for a radio whose sticks do not reach the ends.
- **The throttle stick springs back to the middle**: on for a gamepad. The middle is then the throttle that hovers.

An arming switch that is already on when a flight begins has to be turned off once, as on a real drone.

## What you can fly

| Tab | What it is |
|---|---|
| **School** | eight lessons from the first hover to power loops, dives and a final test, with up to three stars |
| **Race** | laps through gates and round flags against the clock, your best flight or the autopilot |
| **Freestyle** | two minutes of tricks: rolls, flips, spins, power loops, split-S, near misses. Different tricks one after another multiply; a crash loses what was not yet banked |
| **Free flight** | any track without a clock |

Seven tracks come with it: a field, an oval, a slalom, a factory hall, a living room for small drones, one with dives, one
at night. A time counts when you flew it yourself with a drone that can break.

## Draw a track

![The track builder with a track of nine gates and the autopilot's way through them](../images/lab/drone-track.png)

Choose a track in **Track builder** to change a copy of it, or press **New**. The buttons put a gate, a double gate, a dive
gate, a flag, a box, a pole or a tree on the map. Drag to move, drag the round handle to turn, **Delete** removes, **Ctrl+Z**
takes back. Gates are flown in the order of their numbers.

**Check** lets the autopilot fly it and draws its way, or says before which gate it failed. **3-D** shows the track from all
sides, **Fly it** begins at once, saved or not.

## Build a drone

![The workshop: a racing drone with its numbers](../images/lab/drone-workshop.png)

**Workshop** puts a drone together from a frame, motors, propellers and a battery, and works out weight, thrust, top speed and
flight time. Below are the rates, in Betaflight's *Actual* or *Betaflight* form, and the tune with the numbers of the
Betaflight app. The parts are typical of their class, none is a maker's product.

## How real it is

| Part | What is in it |
|---|---|
| **Battery** | voltage by charge, sag by its resistance, all four motors pulling at the same pack |
| **Motors, propellers** | winding, idle current, inertia; thrust that fades with the air through the propeller, ground effect, the rough air of its own wake in a descent, the reaction of the spin on the frame |
| **Body** | mass and inertia from the parts, drag by direction, wind and gusts, one step every millisecond |
| **Flight controller** | gyro with noise, filters, P, I, D and feedforward, airmode, mixer: the structure and units of Betaflight |

A 5 inch build answers a full roll stick within 25 ms. The numbers of the parts are usual values, not measurements of one
drone. There is no multiplayer.

## Send it to other programs

In **Links**, **Send telemetry** sends each picture's state over UDP in the layout of Liftoff's own telemetry (position,
attitude, velocity, gyro, sticks, battery, motor speeds; 97 bytes with everything on). Programs made for it read this too. It goes only to this
computer or its own network.

### Betaflight as the flight controller

Betaflight can be built as a program for the computer (`make TARGET=SITL`). Start it, set it up in the Betaflight app at
`tcp://127.0.0.1:5761` with arming on AUX1 and the modes on AUX2, and choose it under **Flown by**. The Lab sends it the gyro
and the sticks and flies with the motors it answers.

!!! note
    The link follows the packets in Betaflight's source and is tested against a stand-in that speaks them, not yet against
    Betaflight itself.

## Fly it with your own firmware

`examples/mechatronics/drone/drone.yaml` has a complete flight controller in an emulated STM32F405: it reads a gyro over
SPI and a radio receiver over CRSF, holds the angle and sets four motors. A hand on the sticks holds the place that the
sliders ask for. **radio lost** takes the link away: the firmware stops the motors.

1. Open it with **Open ▾** and press **Run**.
2. Drag **height**, **ahead** and **side**, and watch the drone go there.
3. Change `firmware/flight-f405/main.c`, build it with `make`, and run again.

The parts **Quadcopter**, **Radio receiver (CRSF)** and **Hand on a drone's sticks** are in the library for projects of your own.

## Let a program learn it

```python
from embeddyn.mechatronics.drones.env import DroneEnv

env = DroneEnv("oval", "racer")
seen, info = env.reset(seed=1)
while True:
    seen, reward, ended, cut, info = env.step([0, 0.05, 0, -0.5])   # roll, pitch, yaw, throttle: each -1 to 1
    if ended or cut:
        break
```

It has the interface of Gymnasium and does not need the package. It sees 19 numbers in the drone's own axes: speed, which way
is up, turning, the next two gates and the battery. The reward is the way made towards the next gate, 10 for each gate, and
-10 for a crash.

## From the command line

```bash
embeddyn mechatronics drone                       # tracks and drones
embeddyn mechatronics drone oval --laps 3         # can the autopilot fly it, and how fast?
embeddyn mechatronics drone my-track.json --pace 0.65
```

Your tracks, drones and records are files in `~/.local/share/embeddyn/drones` (`EMBEDDYN_DRONES_DIR` names another folder).
