[&larr; Contents](manual.md)

# Panes and layout

pyscopegui opens with four panes: the **Instrument** pane beside **Channels and Plot**, and
underneath them the **Event Log** with the [**Measurements**](plot.md) beside it, taking two
thirds of the width. Turn any of them off or on in the **View** menu, and
*View > Reset layout* (or *Tools > Reset > Reset layout*) puts everything back.

Any other pane -- the Data, Decoded buses, Instrument traffic or Python Console pane -- opens
floating the first time: in front of the window, and still part of it. Dock it, detach it or
leave it floating; wherever it is put is where it opens after that.

If an update changes the set of panes, the saved arrangement cannot be restored --
pyscopegui says so in the [Event Log](event-log.md) -- and the window opens as it first did.

Panes are dockable, so drag them where you like: the arrangement is remembered.

Drag a pane out of the window, or double-click its title bar, and it floats. Hold **Ctrl**
while dragging one, or it will dock again at the first opportunity -- the main window is
looking for somewhere to put it the whole time. Drag it back to dock it, or use
*View > Dock all panes*.

A pane that is out grows two buttons at its top right, and loses them again when it goes
back. Each says what pressing it will do, so **Pin** becomes **Unpin** and **Detach** becomes
**Attach**; hover for what they mean.

Pinning keeps a pane above every other window, pyscopegui's and everyone else's -- except
while pyscopegui is asking a question, when a pinned pane stands down so the dialog can be
seen and answered. Detaching takes it out of its dock altogether, into a window with no
parent: nothing then tries to dock it, it gets a taskbar entry of its own, and it can be sent
to another display and left there. Attaching puts it back where it came from, while closing
that window closes the pane, as closing a docked one does, and *View* shows it again.

The *View* menu ticks every pane that is on screen, a detached one included. Picking a pane
that is out in a window of its own brings that window to the front and leaves it open;
picking a docked one puts it away, and picking it again brings it back.

Which panes are out on their own, and which are pinned, are remembered like the rest of the
settings: a pane left on a second monitor is still there next time.

## More than one plot

*View > Standard panes > Additional Channels and Plot* opens a second
[**Channels and Plot**](plot.md), numbered after the first. Each has settings of its own --
which channels it shows, its own stretch of time, its own voltage axis -- all remembered
separately. The whole capture in one and a few milliseconds of it in the other is what this
is for. Closing a plot only puts it away: asked for again, the one put away comes back, as
it was, and a new one opens only once they are all on screen. *View > Remove pane* is for
one you are finished with for good.

A pane you open arrives **in its own window**, in front of the main one, rather than
squeezing into the space the panes already on screen were using. Drag it into the main window
to dock it, or onto another pane to tab the two together; wherever you leave it is where it
opens next time.

*View > Rename pane* calls one whatever the job calls it. An empty name puts the default
back. Only the label changes -- what identifies a pane to the saved layout is untouched, so
renaming one cannot cost you the arrangement you were renaming.

Closing one puts it away and *View* brings it back. *View > Remove pane* is the other thing:
it closes one for good and forgets it. The first pane of each sort cannot be removed -- that
one is the pane.

## Column widths

*Tools > Settings > Column widths* decides how wide the columns of the lists are -- the
plot's channel list, the Measurements pane, and the tables in *Open capture* for a CSV file.

- **Automatic**, to begin with: every column is as wide as what is in it. There is nothing
  to set and nothing can be dragged, and one long name takes the room it needs.
- **Manual**: a column fits what is in it up to a limit, and can be dragged to any width. A
  dragged width stays -- new rows do not undo it -- and is kept with the
  [workspace](files.md). Double-click a column's edge to have that column fit its contents
  again.

The last column runs to the edge of the pane either way. The readings -- at the cursors in
the channel list, and every number in Measurements -- are as wide as the longest they get,
so that they do not jump about as they change, until they are dragged.

## What a control does

Hold the mouse over a control for its explanation. From the keyboard, **Ctrl+F1** shows the one of
whatever has the focus, in any window and in an open menu; pressed again, it goes away.
**Ctrl+Shift+F1** lists the greyed controls near it, which the keyboard passes over, and explains
each; pressed again, it closes the list. Both
are on the *Help* menu.

On a button with an arrow beside it, such as **Export CSV...**, **Alt+Down** or **F4** opens
what is under the arrow, as it opens the list of a drop-down; **Space** presses the button.

## Light or dark

pyscopegui follows the operating system's light or dark setting. *Tools > Settings > Theme*
overrides it -- **Light** or **Dark** -- and **Match the system** hands it back. The plots
follow it too. Which look Qt draws it in depends on the system:

| System | Style |
|---|---|
| Windows 11 | Qt's Windows 11 style, light and dark |
| Windows 10 and earlier | Qt's style for these has no dark version, so Qt's Fusion style, light and dark alike |
| macOS | Qt's macOS style |
| Linux | Usually Fusion, or the desktop's own Qt style where it sets one |

The style in use is shown greyed out at the bottom of the *Theme* menu, and in the menu's
tooltip, and *Help > Diagnostics...* gives it with the theme. The change is immediate, and
the choice is kept for you on this computer.

## Icons

*Tools > Settings > Show icons* puts a standard icon beside the word on common buttons and
menu items -- Open, Save, Copy, Clear and the like -- to find them at a glance. It is on to
start with; untick it for the words alone. The words are there either way, and the choice is
kept for you on this computer. Only what has a standard picture gets one: the run buttons,
Single and Normal among them, stay words. The icons are Microsoft's Fluent UI System Icons,
shipped with pyscopegui and the same as pycangui's, so they look the same on Windows, Linux
and macOS, drawn in the theme's text colour.
