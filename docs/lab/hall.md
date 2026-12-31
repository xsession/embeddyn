# Production hall

Put a whole hall of machines on its floor, give it its orders, and see when they are ready, how many tools they take, and
what holds them up.

| | |
|---|---|
| **Open it** | the button with the factory in the **RUN** group of the activity bar |
| **Needs** | nothing. **Example** opens a job shop of 44 machines, **Heavy hall** one with large lasers, mills and lathes |
| **Also** | `embeddyn mechatronics hall`, and the tool `hall` of the AI assistants |

![The Hall tab with a job shop that makes three products](../images/lab-hall.png)

## Your first five minutes

1. Press **Example**, then **Estimate**. Each program is worked out first, then the hall runs through its orders 20 times,
   each time with other failures, tool lives and hand times.
2. **When it is ready** has the answer: the middle of all runs, and between which days eight of ten runs lie.
3. **What if** has the same hall with one thing changed: a machine more, a person more, faster or slower cutting.
4. **Hour by hour** has one of the runs. Turn the wheel to zoom, click to see that moment on the floor, press **▶** to play it.
5. Drag a machine to move it. Choose anything in the list at the left to change it at the right, and press **Estimate** again.

![What each machine does over the time of a run](../images/lab-hall-hours.png)

## The answers, with pictures

**Hour by hour**, played: the squares on the floor are the machines, in the colour of what they do.

![One run of the hall, played](../images/lab/hall-play.gif)

**Machines** says what each group did with its time. Look for the row with the most blue: that one holds the hall
up. A row that is mostly orange loses its time with setting up; one that is yellow has no place to put its finished lot.

![The time of each group of machines](../images/lab/hall-machines.png)

**What if** repeats the whole estimate with one thing changed. In the example, one more 3-axis mill brings the
orders forward by 0.7 days, while one more washing machine changes nothing:

![One change at a time, and what it brings](../images/lab/hall-what-if.png)

## Why the hall takes longer than the sum

A planner adds up the times of the programs. The first tab shows how the answer grows from there:

| Bar | What is in it |
|---|---|
| **The programs as written** | the feeds of the programs, in the hours of the shifts, for the slowest machines alone |
| **… with ramps and measured times** | what the machines really need: they speed up and brake at every corner |
| **… with loading and change-overs** | still each row of machines alone |
| **The hall** | everything: lots that wait for a machine, machines that wait for a person or a cart, failures, tool changes, scrap |

## People, breaks and cranes

Everything here is off until you fill it in. **Heavy hall** has all of it set, so start there to see what it does.

| Where | What you can set |
|---|---|
| **A group of people** | how fast they walk and where their room is; who stays in the breaks; how much work by hand varies and people differ; how much longer new work takes; slower after 8 hours and at night; absence; change-overs and loads that go wrong |
| **A machine** | how many people load it, whether it needs a crane, a second table that is loaded while it works, whether each part is done by hand, and who repairs it |
| **An order** | whether lost parts are made again, and after how many days the new raw parts come |
| **The hall** | breaks in each shift, holidays as days from the first Monday (0), and cranes |

**What if** then also has *people like clockwork*: the same hall without the human factors. In the heavy hall they cost about
9 of 42 days. It also tries one more crane, and half of the people staying in the breaks.

People who work late make more mistakes here: 15 % more in the late shift and 28 % more at night. Those figures are for the risk
of accidents, from [Folkard and Lombardi](https://pubmed.ncbi.nlm.nih.gov/16570251/); that mistakes follow them is an assumption.
The other numbers in the example are guesses for planning, not measurements. Put in your own.

## Where the times come from

| A program that is | Its time and wear |
|---|---|
| **G-code that mills a block** | is cut out of the block, as in [one part on three mills](../machines/mills/index.md): the time with ramps, and for each tool how long it cuts and how fast. Give the corners of the block and the cutters T1, T2, … |
| **G-code of a printer, a laser, a plotter** | the time with ramps. Heating and homing are not in it |
| **said by hand** | the seconds of a part, and how many parts a tool lasts |

The times of milling programs agree with the emulated controllers of the example mills, whose firmware runs the same G-code: 168 s against
165 s on 3 axes, 161 s against 159 s on 4 axes and 175 s against 175 s on 5 axes. A real machine can differ more.

A program is worked out once. After that its answer is kept until the program, the block or the material changes.

## Make it yours: measured times and tools

The estimate is as good as what you put in. Two things make it better at once:

- **Measured times of a part** (in a program): the estimate moves to their mean and takes their spread.
- **Tools that were worn out** (in a tool): the cutting speed and the minutes that each one lasted. One speed moves the life
  from the table to yours. Two speeds that differ by 10 % or more also give how fast the life falls with speed.

!!! warning "Tool life from a table is a guess"
    Without your own tools, the life comes from a table for each material. For your cutter, coating and clamping it can differ
    by a factor of two and more. The **Tools** tab says which tools that is true for.

## How it is worked out

- **Tool life** follows Taylor's line: `minutes = usual minutes × (usual speed / speed) ^ exponent`. Single tools differ round
  it (a Weibull distribution). A tool is changed at the share of its life that you set, or breaks before. A break can cost the part.
- **Failures** come after so many hours of work on average, and take a random time to repair. Repairs go on outside the shifts.
- **People** belong to a group with its shifts. A machine that does not need somebody beside it goes on after the shift, until
  its load is done.
- **What if** gives every line the same chances and compares run by run. *Within chance* means that these runs cannot tell the
  difference from luck; more runs can.

What is not in it: tools that are shared or sharpened again, people who help out in another group, and overtime. The estimate has been checked against sums that can be done by hand,
not against a real hall.

## From the command line

```bash
embeddyn mechatronics hall --example my.hall.yaml
embeddyn mechatronics hall --example heavy.hall.yaml --kind heavy
embeddyn mechatronics hall my.hall.yaml
```

Halls that you save in the Lab are files too, in `~/.local/share/embeddyn/halls` (or `$EMBEDDYN_HALLS_DIR`). Paths of programs in
them count from that folder.
