# Accessibility

pyscopegui should be usable by anybody who measures with an oscilloscope or a logic analyser,
including people who use a keyboard and no mouse, a screen reader, large text, or a high
contrast theme. This page is what is aimed for, not a claim of conformance to a standard.

## What is aimed for

- **Keyboard.** Everything can be reached and used without a mouse, the control that has the
  focus can be seen, and nothing traps it. **Ctrl+F1** shows the tooltip of the control that has
  the focus, and **Ctrl+Shift+F1** explains the greyed controls near it.
- **Screen readers.** Every control has a name that says what it does, and warnings, errors and
  the end of a run are announced.
- **Text size and scaling.** The window follows the system's text size and display scaling, and
  stays usable at twice the ordinary size.
- **Colour.** Colour is never the only thing that says something, and what is coloured can be
  read in the light, dark and high contrast themes.
- **The command line.** `--help` says what each option does, and a failure says why and exits
  with a code that is not zero.

## Known limitations

- What the **plots** show is not described to a screen reader. What each channel reads at the
  cursors is in the channel list, and what it measures is in the Measurements pane.
- Traces are told apart on the plot by colour alone until *Tools > Settings > Shapes on the traces*
  is ticked. Each is in a shade that can be made out on the light or the dark background, but a
  colour you choose is drawn as you chose it, and a reference is drawn faded. Right-click a channel,
  or press the Menu key on it, to choose its colour.
- With the system's text size turned up, the icons on buttons and in menus stay their usual size
  beside the larger words. Display scaling enlarges both.

## Reporting a barrier

Use the
[accessibility form](https://github.com/davhodg/pyscopegui/issues/new?template=accessibility.yml).
Say what you were trying to do, what happened, and the operating system, text size, theme or
assistive technology where it matters. You do not need to say why you work the way you do.

pyscopegui is looked after by one person, [@davhodg](https://github.com/davhodg), in their own
time, so no date is promised. Every report is read and answered, with a way round where there is
one, and you are asked whether a fix works before the issue is closed.

## For contributors

A change to what is on screen keeps to these:

- **No font and no size in pixels written into a pane.** The fixed-pitch font comes from
  `pyscopegui/ui/fonts.py`, which follows the system's text size.
- **Colour is not the only signal.** A word, a mark or a tooltip says it too.
- **A colour drawn on the plot goes through `pyscopegui/ui/shades.py`**, which keeps its hue and
  darkens or lightens it until it has the contrast it needs: 3:1 for a line, 4.5:1 for text.
- **A row of controls that could be wide is a `WrapRow`**, from `pyscopegui/ui/wrap_row.py`, which
  goes on to another line at a large text size.
- **A menu with tooltips is given to `explain.in_menu`**, so that the keys work in it too. The
  end of something that takes a while is told to a screen reader with `events.announce`.
- **A new control can be reached with the keyboard and has a name**, a button that is only a
  symbol included. `tests/test_accessibility.py` fails for one without.
- **A new dialog is made from `pyscopegui/ui/dialog.py`**, which starts the keyboard on the first
  field, and is added to the dialogs that test looks at.

Try it with the text size turned up, and with the keyboard alone, before sending it.
