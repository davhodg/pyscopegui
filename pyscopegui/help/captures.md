[&larr; Contents](manual.md)

# Saving and opening captures

## Saving

*File > Save capture...* keeps everything held, of every instrument on the first plot, in a
file to open again later exactly as it is: every sample as it was held, each channel's name,
unit and colour, the sample rate, and where the trigger was. It opens showing what was shown:
every channel is saved, ticked or not, and each is ticked again as it was on the plot it was
saved from, and on the axis it was put on by hand, [Y1 or Y2](plot.md). With several instruments there
is a file for each, named for it -- `capture-DS1054Z.pyscp`, `capture-2204A.pyscp` -- as
[Export CSV](plot.md) does. A large one is written while the instruments go on running,
with a bar showing how far it has got, and **Cancel**.

Each channel is saved as it is held. A PicoScope's channels are the scope's own 16-bit
counts, with what they are in volts -- a third smaller than volts once compressed -- and
every logic input is a bit a sample, which its long runs at one level make next to nothing:
a tenth of what it took before, or less. Opened again, a mixed-signal scope's inputs are back
in their ports, eight to a byte, as the scope sent them. A file saved by an earlier
pyscopegui, all volts and bytes, still opens.

A capture is a `.pyscp`, a name of pyscopegui's own so that it can be double-clicked. It is
a numpy `.npz` under that name, so a script can read it too:

```python
import json, numpy as np

held = np.load("capture.pyscp")
meta = json.loads(str(held["meta"]))
first = meta["channels"][0]
if first["kind"] == "analog":
    samples = held["channel0"].astype(np.float64)
    if first["counts"]:  # the scope's counts: into volts, a stretch at a time
        scales = meta["scales"][first["key"]]
        for (start, per_count, offset), after in zip(scales, scales[1:] + [[len(samples)]]):
            samples[start : after[0]] = samples[start : after[0]] * per_count - offset
else:  # a logic input, a bit a sample
    samples = np.unpackbits(held["bits0"])[: meta["samples"]]
seconds = np.arange(len(samples)) / meta["rate"]
```

## Opening

*File > Open capture...* opens one or more files, each as an instrument of its own: a tab in
the [Instrument](instruments.md) pane, *File*, *File 2* and so on -- point at one to see which
file it is -- and its channels on the plot beside the instruments that are open, lined up on
its trigger. Everything that works on an
instrument works on it -- the channel list, [cursors](plot.md), colours, Export, the
[Python Console](console.md) -- and the cross on its tab closes it.

It is read as a snapshot of a scope's screen is: all of it is put on the plot, there is no
trigger to set, and **Read** puts it there again. The file is read again each time it is
opened, so one written since is seen as it is now.

A file of pyscopegui's own opens as it was saved: a `.pyscp`, or a `.npz`, as captures were
saved before. A **CSV** opens through a dialog first.

### By double-clicking it

A `.pyscp` opens in pyscopegui when it is double-clicked, once pyscopegui has been made what
opens it: by ticking *Open .pyscp captures with pyscopegui* when installing, or with *Tools >
Settings > Open captures with pyscopegui* however it was installed -- a source folder, pip, or
the installer with that left unticked. It is for you only, so no administrator is asked.

A `.npz` is numpy's, and other programs' too, so pyscopegui is not made what opens one: on
Windows it is offered under *Open with*, and whatever opens them now keeps them.

With pyscopegui already open, a capture double-clicked goes to that window, which comes to the
front, rather than to a second pyscopegui.

## As a reference

Tick **Draw as a reference**, in the Instrument pane, for a capture that has been opened, and
its traces are drawn faded and behind the instruments' own: a known good capture, say, with
what a scope shows now drawn over it, lined up on the trigger. What has changed -- an edge
that comes later, a level that is lower, a glitch that was not there -- is plain to see.

The channel list says *reference* beside each of its channels, and cursors read it as they
read any other channel, so the two can be compared in numbers as well. It is kept with the
[workspace](files.md); untick it to draw the capture as any other.

## Kept for next time

What is on the first plot when pyscopegui is closed is kept in the [workspace](files.md),
without asking, and opened again the next time that workspace is: a capture for each
instrument, as *File > Open capture...* would open it, with the Event Log saying so. The
instrument chosen stays chosen, and the cross on a capture's tab takes it away. Closing with
nothing new on the plot keeps what was kept before; a capture opened from a file is in its
file already, and is not kept again.

Up to 200 MB, as it is held, is kept whole: every Rigol or Tektronix sweep, and most PicoScope
runs. A longer stream is cut to its newest part, and never to less than the plot shows, so
that a trigger on the screen is in it. The Event Log says what was cut when it is opened:
*PicoScope 2000: kept the last 12 s of 3 min: the rest was over the 200 MB limit.* For
everything, *File > Save capture...*.

*Tools > Settings > Last capture* chooses:

| Choice | What it does |
|--------|--------------|
| Keep it, the newest 200 MB of a longer one | As above, and to begin with |
| Keep it, asking first about one over 200 MB | Asks whether to keep all of it, the newest 200 MB, or none |
| Keep it only when it is under 200 MB | A longer one is not kept, and the Event Log says so next time |
| Do not keep it | Nothing is kept |

It is kept in the workspace's folder, in `last capture`, and is replaced only once the new
one is all written: if Windows shuts down part way, the one before is still there.

## Opening a CSV

pyscopegui's own **Export CSV** is right as it opens: press **Open**. Anything else -- a
scope's own CSV, a spreadsheet's -- may have lines of its own at the top, or columns that are
not channels, and the dialog is where they are left out:

| Setting | What it does |
|---------|--------------|
| Skip lines | Lines at the top that are not the table: a scope's settings, say |
| Separator | Comma, semicolon or tab. It is found by itself, and can be changed |
| The first row is names | Whether the first row after those skipped names the columns |
| Sample rate | For a file with no column of time: how many rows a second |

Below them are the first rows as they would be read, and a line for each column:

- **Use** -- untick a column to leave it out. A column that is not numbers starts unticked.
- **Name** -- what the channel is called.
- **Is** -- **Time**, an **Analog** channel, or a **Logic** one, 0 or 1. One column can be
  time: the sample rate is worked out from it, and nought on it is where the plot measures
  time from. A column of only noughts and ones with no unit starts as logic.
- **Unit** -- what an analog channel is measured in.

Times that are not evenly spaced are read as if they were, and the
[Event Log](event-log.md) says so: a channel is drawn a sample at a time, at one rate. How
the file was read is kept with the workspace, so it opens the same way next time.
