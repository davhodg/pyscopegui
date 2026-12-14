# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 davhodg
"""Tektronix TDS200, TDS1000, TDS2000 and TPS2000 scopes, over a serial port or USB.

One family, with one set of commands: lines of text, answered in text, and a
waveform as a block of bytes. They differ in how many channels they have and
in what they are plugged in by. The TPS2000 has an RS-232 port of its own and
the older TDS scopes have one on a module, used here through pyserial; the
later ones -- the TDS1000B and TDS2000B -- have a USB port on the back
instead, used through a VISA library (see pyscopegui.backends.visa). The
commands are the same either way, and are kept apart from the link.

A waveform is 2500 points, and RS-232 is slow: about three seconds a channel
at 9600 baud. So over a serial port this is for taking a capture off the
scope, not for watching one; USB takes a moment. Like any scope that
triggers itself it sends sweeps, each a capture complete in itself.

Two ways of reading. The scope can be set up from here and made to take one
sweep after another. Or it can be left exactly as it is, and what is on its
screen read off: the way to fetch something that was captured at the bench.
"""

from __future__ import annotations

import math
import queue
import re
import time
from dataclasses import dataclass

import numpy as np
from PySide6.QtCore import QObject, QThread, Signal

from pyscopegui.backends import probes, visa
from pyscopegui.backends.base import AS_SET, Block, Channel, Instrument, Setting
from pyscopegui.backends.kept import CHECK, check_setting, checks, same
from pyscopegui.core.traffic import traced

CHANNELS = ("CH1", "CH2", "CH3", "CH4")
#: Divisions on the screen: across, and up.
ACROSS = 10
UP = 8
POINTS = 2500

#: Seconds to wait for an answer to a question, and for a waveform, which at
#: the slowest speed the scope has is most of a minute by itself.
ANSWER_S = 3.0
#: Seconds the scope may take over one setting. A scope may take most of a
#: second over some, so thirty of them is half a minute. Each is sent once
#: the one before is done, so that the scope never has a queue of them, and
#: this is how long each may take before the scope is taken to have gone.
SETTING_S = 15.0
#: Seconds a scope opened just after it was sent a set-up may take to answer
#: who it is: it answers once it has done what it was sent, which can be
#: most of a minute.
BUSY_S = 60.0
#: Said when a scope that did not answer may only have been busy.
BUSY_HINT = (
    " If it was being set up a moment ago it may still be busy with that: wait until it "
    "has finished, and press Open again."
)
WAVEFORM_BITS = (POINTS + 16) * 10

SET_UP = "set"
AS_IS = "asis"
SAMPLE, PEAK, AVERAGE = "SAMPLE", "PEAKDETECT", "AVERAGE"

#: Seconds between two looks at whether it has taken its sweep, and between
#: two looks at whether anything has been asked while it is not running.
POLL_S = 0.2
#: How many questions are asked in one line: answered together, in one wait.
ASKED_TOGETHER = 10
#: What a waveform is, as the scope describes it: the time a point, where
#: nought is, the trigger's point, and volts a count and nought volts in counts.
WAVEFORM = ("XINCR", "XZERO", "PT_OFF", "YMULT", "YOFF")
IDLE_S = 0.1
#: How long the scope is left stopped before it is asked who it is again, to
#: see that it is still there: while it runs, every look at whether it has
#: taken its sweep says so, but stopped, nothing is sent it, and a scope
#: switched off or unplugged would not be noticed until the next Run. It is
#: given as long to answer as a setting, which it may still be busy with.
CHECK_S = 5.0
#: How near the trigger the signal has to cross the level, in samples, for
#: the sweep to count as triggered and not as taken because nothing came.
NEAR_TRIGGER = 3


class ScopeError(Exception):
    """The scope could not be reached, or stopped answering. In words for the Event Log."""


#: How the scope is plugged in: the RS-232 port the older models have, or the
#: USB port on the back of the later ones. The commands are the same on both.
SERIAL, USB = "serial", "usb"
#: Tektronix's USB vendor id, as a VISA library writes it in hex and in decimal.
TEKTRONIX_USB = ("0X0699", "::1689::")
#: Tektronix's instruments on USB, and what is said about them.
MAKER = visa.Maker(
    "Tektronix",
    TEKTRONIX_USB,
    library=(
        "Tektronix's TekVISA is one, as are National Instruments' and Keysight's. A serial "
        "port needs none."
    ),
    check=(
        "Check the cable, and that the scope's USB port on the back is set for a computer "
        "and not a printer."
    ),
    error=ScopeError,
    answer_s=ANSWER_S,
)


#: Each channel in the colour the scope's own screen draws it in.
COLOURS = {"CH1": "#f2e600", "CH2": "#00b3ff", "CH3": "#ff40d0", "CH4": "#33cc33"}


# --- the settings ---------------------------------------------------------------------------
def _engineering(value: float, unit: str) -> str:
    for scale, prefix in ((1.0, ""), (1e-3, "m"), (1e-6, "u"), (1e-9, "n")):
        if value >= scale * 0.999:
            return f"{value / scale:g} {prefix}{unit}"
    return f"{value:g} {unit}"


#: Seconds a division: 1, 2.5 and 5 in each power of ten, from 5 ns to 50 s.
TIMES = tuple(
    round(m * 10.0**e, 10) for e in range(-9, 2) for m in (1, 2.5, 5) if 5e-9 <= m * 10.0**e <= 50
)
PROBES = probes.RATIOS
#: The ratios every model's own probe setting has: the older ones have no
#: more. Any other is counted here, with the scope told 1x.
TOLD = (1, 10, 100, 1000)
#: Volts a division as the screen shows them, probe and all: 2 mV to 5 V
#: through a 1x probe, and so on up through the others.
SCALES = tuple(
    sorted({round(m * 10.0**e, 4) for e in range(-3, 4) for m in (1, 2, 5) if m * 10.0**e >= 2e-3})
)
COUPLINGS = (("DC", "DC"), ("AC", "AC"), ("GND", "Ground"))
BAUDS = (19200, 9600, 4800, 2400, 1200, 600, 300)
NO_FLOW, HARD_FLOW = "none", "hard"
#: What the scope ends each answer with, by the name its menu gives it.
ENDS = {"LF": b"\n", "CR": b"\r", "CR/LF": b"\r\n", "LF/CR": b"\n\r"}
#: Parity, by the name the scope's menu gives it -> the letter pyserial knows it by.
PARITIES = {"None": "N", "Even": "E", "Odd": "O"}
_AS_THE_SCOPE = "As the scope is set, under Utility > Options > RS232 Setup."
ACQUISITIONS = ((SAMPLE, "Sample"), (PEAK, "Peak detect"), (AVERAGE, "Average"))
AVERAGES = (4, 16, 64, 128)

_ONLY_SET_UP = "\nUsed when the scope is set up from here, and not when it is read as it is."


def serial_ports() -> list[tuple[str, str]]:
    """The serial ports there are now, as (name, what to call it in a list).

    Nothing where pyserial is not installed: opening says so.
    """
    try:
        from serial.tools import list_ports
    except ImportError:
        return []
    found = []
    for port in sorted(list_ports.comports(), key=lambda port: port.device):
        said = port.description or ""
        # Windows describes a port with its name at the end, which is said already.
        if said and said != "n/a" and said != port.device:
            found.append((port.device, f"{port.device}   {said}"))
        else:
            found.append((port.device, port.device))
    return found


def usb_scopes() -> list[tuple[str, str]]:
    """The Tektronix scopes on USB now, as (serial number, what to call it in a list)."""
    return visa.plugged_in(MAKER)


def make_settings(channels: int = 4) -> tuple[Setting, ...]:
    """The settings to offer for a scope with this many channels."""
    made = [
        Setting(
            "connection",
            "Connection",
            SERIAL,
            choices=((SERIAL, "Serial port"), (USB, "USB")),
            group="Connection",
            closed=True,
            tip=(
                "How the scope is plugged in: the RS-232 port the older models have,\n"
                "or the USB port on the back of the later ones. USB needs a VISA\n"
                "library. Changed while the scope is closed."
            ),
        ),
        Setting(
            "usb",
            "USB device",
            "",
            group="Connection",
            closed=True,
            needs=("connection", USB),
            found=usb_scopes,
            empty="First Tektronix found",
            tip=(
                "Which scope, where more than one is plugged in. The list is of\n"
                "those plugged in now; a serial number can be typed too. Left\n"
                "empty, the first Tektronix found is used. Changed while the scope is closed."
            ),
        ),
        Setting(
            "port",
            "Port",
            "",
            group="Connection",
            closed=True,
            needs=("connection", SERIAL),
            found=serial_ports,
            empty="Choose a port",
            tip=(
                "The serial port the scope is on. The list is of the ports there are\n"
                "now; a name can be typed too: COM3 on Windows, /dev/ttyUSB0 on\n"
                "Linux. Changed while the scope is closed."
            ),
        ),
        Setting(
            "baud",
            "Speed",
            9600,
            choices=tuple((baud, f"{baud} baud") for baud in BAUDS),
            group="Connection",
            closed=True,
            needs=("connection", SERIAL),
            beside="port",
            named=False,
            tip=(
                "As the scope is set, under Utility > Options > RS232 Setup. The\n"
                "fastest it has is the one to choose, on the scope and here.\n"
                "Changed while the scope is closed."
            ),
        ),
        Setting(
            "flow",
            "Flow control",
            HARD_FLOW,
            choices=((HARD_FLOW, "Hard flagging (RTS/CTS)"), (NO_FLOW, "None")),
            group="Connection",
            closed=True,
            needs=("connection", SERIAL),
            tip=(
                "As the scope is set, under Utility > Options > RS232 Setup. Hard\n"
                "flagging needs a cable with all its wires. Soft flagging is not\n"
                "offered: a waveform is sent as bytes that it would mistake for\n"
                "its own. Changed while the scope is closed."
            ),
        ),
        Setting(
            "parity",
            "Parity",
            "None",
            choices=tuple((name, name) for name in PARITIES),
            group="Connection",
            closed=True,
            needs=("connection", SERIAL),
            tip=_AS_THE_SCOPE + "\nChanged while the scope is closed.",
        ),
        Setting(
            "eol",
            "End of line",
            "LF",
            choices=tuple((name, name) for name in ENDS),
            group="Connection",
            closed=True,
            needs=("connection", SERIAL),
            beside="parity",
            tip=(
                _AS_THE_SCOPE + " It is what the scope ends each\n"
                "answer with, and an answer is waited for until it comes.\n"
                "Changed while the scope is closed."
            ),
        ),
        Setting(
            "read",
            "Reading",
            SET_UP,
            choices=((SET_UP, "Set it up, and take sweeps"), (AS_IS, "What it shows, as it is")),
            group="Sampling",
            tip=(
                "Set up from here, the scope is put as this pane says and takes one\n"
                "sweep after another. As it is, nothing on the scope is changed and\n"
                "what is on its screen is read off: for fetching something that\n"
                "was captured at the bench."
            ),
        ),
        Setting(
            "time_div",
            "Time",
            1e-3,
            choices=tuple((t, _engineering(t, "s/div")) for t in TIMES),
            group="Sampling",
            live=True,
            needs=("read", SET_UP),
            tip="Seconds a division, of the ten across the scope's screen.",
        ),
        Setting(
            "acquire",
            "Acquisition",
            SAMPLE,
            choices=ACQUISITIONS,
            group="Sampling",
            live=True,
            needs=("read", SET_UP),
            beside="time_div",
            tip=(
                "How the scope makes each point. Sample keeps one sample for each.\n"
                "Peak detect keeps the lowest and highest, so nothing narrow is\n"
                "missed. Average takes several sweeps and averages them, which is\n"
                "quieter and needs a signal that repeats."
            ),
        ),
        Setting(
            "averages",
            "Averages",
            16,
            choices=tuple((count, str(count)) for count in AVERAGES),
            group="Sampling",
            live=True,
            needs=("acquire", AVERAGE),
            tip="How many sweeps go into each average.",
        ),
        check_setting(needs=("read", SET_UP)),
    ]
    for number in range(1, channels + 1):
        group = f"Channel {number}"
        made += [
            Setting(
                f"enabled_{number}",
                "Enabled",
                number == 1,
                group=group,
                needs=("read", SET_UP),
                tip=(
                    f"Whether channel {number} is read. Set up from here, it is also\n"
                    "switched on or off on the scope. Read as it is, the channels read\n"
                    "are the ones the scope is showing."
                ),
            ),
            Setting(
                f"scale_{number}",
                "Scale",
                1.0,
                choices=tuple((v, probes.per_division(v, "V")) for v in SCALES),
                asides=tuple(f"({probes.either_side(v * UP / 2, 'V')})" for v in SCALES),
                group=group,
                live=True,
                needs=("read", SET_UP),
                tip=(
                    "Volts a division, of the eight up the screen, with the probe counted.\n"
                    "The list gives what each reads either side of the middle of the screen."
                    + _ONLY_SET_UP
                ),
            ),
            Setting(
                f"offset_{number}",
                "Offset",
                0.0,
                minimum=-1000.0,
                maximum=1000.0,
                decimals=3,
                unit="V",
                step=0.1,
                group=group,
                live=True,
                beside=f"scale_{number}",
                needs=("read", SET_UP),
                tip=(
                    "Added to the signal before it is drawn: it moves nought volts up the screen."
                    + _ONLY_SET_UP
                ),
            ),
            Setting(
                f"coupling_{number}",
                "Coupling",
                "DC",
                choices=COUPLINGS,
                group=group,
                live=True,
                needs=("read", SET_UP),
            ),
            Setting(
                f"limit_{number}",
                "20 MHz limit",
                False,
                group=group,
                live=True,
                beside=f"coupling_{number}",
                needs=("read", SET_UP),
                tip="Leave out what is above 20 MHz, which for a slow signal is noise.",
            ),
            *probes.settings(str(number), group, needs=("read", SET_UP), tip=_ONLY_SET_UP),
        ]
    return tuple(made)


SETTINGS = make_settings()


def channels_of(model: str) -> int:
    """How many channels a model has: four where its number ends in 4, and two otherwise.

    TDS224, TDS2014, TDS2024, TPS2014 and TDS2004B have four; TDS210, TDS1002,
    TDS2012, TPS2012 and TDS1001B have two.
    """
    digits = re.findall(r"\d+", model)
    return 4 if digits and digits[-1].endswith("4") else 2


def _nearest(value: object, allowed: tuple, default: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return min(allowed, key=lambda a: abs(a - number))


class Settings:
    """What settings.json holds for this scope, made safe: anything odd is the default."""

    def __init__(self, options: object = None) -> None:
        options = options if isinstance(options, dict) else {}
        #: On USB, and which scope there, if it was said; on a serial port otherwise.
        self.usb = options.get("connection") == USB
        self.usb_device = str(options.get("usb") or "").strip()
        self.port = str(options.get("port") or "").strip()
        self.baud = int(_nearest(options.get("baud"), BAUDS, 9600))
        self.hard_flow = options.get("flow") != NO_FLOW
        self.parity = PARITIES.get(options.get("parity"), "N")
        #: What the scope ends each answer with.
        self.eol = ENDS.get(options.get("eol"), b"\n")
        #: Read what the scope shows, and change nothing on it.
        self.as_is = options.get("read") == AS_IS
        #: Whether every run looks at how the scope is set, or only opening it does.
        self.check = checks(options)
        self.time_div = _nearest(options.get("time_div"), TIMES, 1e-3)
        acquire = options.get("acquire")
        self.acquire = acquire if acquire in dict(ACQUISITIONS) else SAMPLE
        self.averages = int(_nearest(options.get("averages"), AVERAGES, 16))
        self.enabled: dict[str, bool] = {}
        self.scale: dict[str, float] = {}
        self.offset: dict[str, float] = {}
        self.coupling: dict[str, str] = {}
        self.probe: dict[str, probes.Probe] = {}
        self.limit: dict[str, bool] = {}
        for number, key in enumerate(CHANNELS, start=1):
            enabled = options.get(f"enabled_{number}")
            self.enabled[key] = enabled if isinstance(enabled, bool) else number == 1
            self.scale[key] = _nearest(options.get(f"scale_{number}"), SCALES, 1.0)
            try:
                self.offset[key] = min(max(float(options.get(f"offset_{number}", 0.0)), -1e3), 1e3)
            except (TypeError, ValueError):
                self.offset[key] = 0.0
            coupling = options.get(f"coupling_{number}")
            self.coupling[key] = coupling if coupling in ("DC", "AC", "GND") else "DC"
            self.probe[key] = probes.read(options, str(number), told=TOLD)
            self.limit[key] = options.get(f"limit_{number}") is True

    def keys(self, channels: int = 4) -> list[str]:
        """The channels that are on, in order, of as many as the scope has."""
        return [key for key in CHANNELS[:channels] if self.enabled[key]]


@dataclass(frozen=True)
class Trigger:
    """What the scope is to trigger on."""

    #: "CH1" to "CH4", or None for no trigger: sweeps one after another.
    source: str | None = None
    level: float = 0.0
    rising: bool = True
    #: Where the trigger sits across the screen, from 0 at its left to 1 at its right.
    position: float = 0.5
    #: Take the sweep anyway when no trigger comes.
    auto: bool = True


def setup(settings: Settings, trigger: Trigger, channels: int = 4) -> dict[str, str]:
    """Every command that sets the scope up, as what is set -> what to.

    Kept apart like this so that a change sends only what changed.
    """
    wanted: dict[str, str] = {}
    for key in CHANNELS[:channels]:
        wanted[f"SELECT:{key}"] = "ON" if settings.enabled[key] else "OFF"
        if not settings.enabled[key]:
            continue
        # The probe first: the scope scales what it has by it when it changes.
        # A current probe is 1x to the scope, which is told its volts.
        probe = settings.probe[key]
        wanted[f"{key}:PROBE"] = str(probe.told)
        wanted[f"{key}:COUPLING"] = settings.coupling[key]
        wanted[f"{key}:SCALE"] = f"{probe.at_scope(settings.scale[key]):g}"
        # The scope places a trace in divisions up the screen, not in volts.
        wanted[f"{key}:POSITION"] = f"{settings.offset[key] / settings.scale[key]:g}"
        wanted[f"{key}:BANDWIDTH"] = "ON" if settings.limit[key] else "OFF"
    wanted["ACQUIRE:MODE"] = settings.acquire
    if settings.acquire == AVERAGE:
        wanted["ACQUIRE:NUMAVG"] = str(settings.averages)
    wanted["HORIZONTAL:MAIN:SCALE"] = f"{settings.time_div:g}"
    # The scope's position is where the middle of its screen is, measured
    # from the trigger: nought has the trigger in the middle.
    position = trigger.position if trigger.source is not None else 0.5
    wanted["HORIZONTAL:MAIN:POSITION"] = f"{(0.5 - position) * ACROSS * settings.time_div:g}"
    triggered = trigger.source in CHANNELS[:channels] and settings.enabled[trigger.source]
    if triggered:
        wanted["TRIGGER:MAIN:TYPE"] = "EDGE"
        wanted["TRIGGER:MAIN:EDGE:SOURCE"] = trigger.source
        wanted["TRIGGER:MAIN:EDGE:SLOPE"] = "RISE" if trigger.rising else "FALL"
        level = settings.probe[trigger.source].at_scope(trigger.level)
        wanted["TRIGGER:MAIN:LEVEL"] = f"{level:g}"
    # The scope gives up waiting by itself when it is told it may.
    wanted["TRIGGER:MAIN:MODE"] = "AUTO" if trigger.auto or not triggered else "NORMAL"
    return wanted


#: What each of a channel's commands sets, by the start of the pane's key for it.
_CHANNEL_KEYS = {
    "PROBE": "probe",
    "COUPLING": "coupling",
    "SCALE": "scale",
    "POSITION": "offset",
    "BANDWIDTH": "limit",
}
_SCOPE_KEYS = {
    "ACQUIRE:MODE": "acquire",
    "ACQUIRE:NUMAVG": "averages",
    "HORIZONTAL:MAIN:SCALE": "time_div",
}
#: The pane's settings the scope holds: each channel's sensitivity too, which
#: the scope is not told but which goes into its scale and offset.
KEPT = frozenset(
    {
        *_SCOPE_KEYS.values(),
        *(
            f"{what}_{n}"
            for n in range(1, len(CHANNELS) + 1)
            for what in (*_CHANNEL_KEYS.values(), "enabled", "sensitivity")
        ),
    }
)


def read_back(channels: int = 4) -> tuple[str, ...]:
    """Every command that sets one of the pane's settings, on a scope with this
    many channels: what it is asked back, to see how it is set. Not the
    trigger's, which the toolbar has."""
    return (
        *(f"SELECT:{key}" for key in CHANNELS[:channels]),
        *(f"{key}:{what}" for key in CHANNELS[:channels] for what in _CHANNEL_KEYS),
        *_SCOPE_KEYS,
    )


#: What the trigger toolbar sets, whatever is chosen there.
TRIGGER_COMMANDS = (
    "TRIGGER:MAIN:TYPE",
    "TRIGGER:MAIN:EDGE:SOURCE",
    "TRIGGER:MAIN:EDGE:SLOPE",
    "TRIGGER:MAIN:LEVEL",
    "TRIGGER:MAIN:MODE",
)


def key_of(command: str) -> str | None:
    """The pane's setting a command sets: "CH2:SCALE" -> "scale_2". None for
    one that sets none of them -- the trigger's."""
    if command.startswith("SELECT:CH"):
        return f"enabled_{command[-1]}"
    if command.startswith("CH"):
        key, _, what = command.partition(":")
        start = _CHANNEL_KEYS.get(what)
        return f"{start}_{key[2:]}" if start else None
    return _SCOPE_KEYS.get(command)


def as_set(said: dict[str, str], settings: Settings) -> dict[str, object]:
    """The pane's settings as the scope has them, from what it said when asked
    read_back: key -> value, as the pane holds it. Its scales are through its
    own probe setting, and through the pane's probe where the scope has what it
    was told for that -- a current probe, or a ratio it has not got, is 1x to
    it. Anything it said that the pane has no way to say is left out."""
    got: dict[str, object] = {}

    def number(command: str) -> float | None:
        try:
            return float(said[command])
        except (KeyError, ValueError):
            return None

    for n, key in enumerate(CHANNELS, start=1):
        if f"SELECT:{key}" in said:
            got[f"enabled_{n}"] = said[f"SELECT:{key}"].strip().upper() in ("1", "ON")
        probe = settings.probe[key]
        ratio = number(f"{key}:PROBE")
        if ratio is not None and not math.isclose(ratio, probe.told):
            nearest = min(PROBES, key=lambda r: abs(r - ratio))
            got[f"probe_{n}"] = nearest
            probe = probes.Probe(nearest, told=nearest if nearest in TOLD else 1)
        coupling = said.get(f"{key}:COUPLING", "").strip().upper()
        if coupling in ("DC", "AC", "GND"):
            got[f"coupling_{n}"] = coupling
        scale = number(f"{key}:SCALE")
        if scale is not None:
            scale *= probe.from_scope
            got[f"scale_{n}"] = round(scale, 9) if probe.current else _nearest(scale, SCALES, 1.0)
            # Its position is in divisions up the screen.
            if (position := number(f"{key}:POSITION")) is not None:
                got[f"offset_{n}"] = round(position * float(got[f"scale_{n}"]), 9)
        if f"{key}:BANDWIDTH" in said:
            got[f"limit_{n}"] = said[f"{key}:BANDWIDTH"].strip().upper() in ("1", "ON")
    mode = said.get("ACQUIRE:MODE", "").strip().upper()
    for value, _label in ACQUISITIONS:
        if mode and (value.startswith(mode) or mode.startswith(value)):
            got["acquire"] = value
    if (averages := number("ACQUIRE:NUMAVG")) is not None:
        got["averages"] = int(_nearest(averages, AVERAGES, 16))
    if (time_div := number("HORIZONTAL:MAIN:SCALE")) is not None:
        got["time_div"] = _nearest(time_div, TIMES, 1e-3)
    return got


def differences(
    settings: Settings, trigger: Trigger, said: dict[str, str], channels: int = 4
) -> dict[str, object]:
    """The pane's settings the scope does not have as they were to be sent:
    key -> what it has instead, or None where the pane cannot say it. Only
    what it has said is compared."""
    wanted = setup(settings, trigger, channels)
    has = as_set(said, settings)
    found: dict[str, object] = {}
    for command, to in wanted.items():
        key = key_of(command)
        if key is None or command not in said:
            continue
        # The scope moves a trace in steps of a part of a division.
        close = 0.02 if command.endswith(":POSITION") else 0.0
        if not same(to, said[command], close):
            found[key] = has.get(key)
    return found


def crossed(samples: np.ndarray, at: int, level: float, rising: bool) -> bool:
    """Whether the signal goes through the level at this sample, the way asked for.

    The scope does not say whether a sweep was triggered or taken because
    nothing came, so the samples either side of where the trigger is are
    looked at instead.
    """
    before = samples[max(at - NEAR_TRIGGER, 0) : at + 1]
    after = samples[at : at + NEAR_TRIGGER + 1]
    if not len(before) or not len(after):
        return False
    if rising:
        return bool(before.min() <= level <= after.max()) and bool(before.min() < after.max())
    return bool(after.min() <= level <= before.max()) and bool(after.min() < before.max())


# --- the wire -------------------------------------------------------------------------------
def open_port(port: str, baud: int, hard_flow: bool, parity: str = "N"):
    """The serial port, opened. ImportError where pyserial is not installed."""
    import serial  # here, so that the other instruments do not need it

    return serial.Serial(
        port,
        baudrate=baud,
        # Eight, whatever the parity: a waveform is sent as whole bytes.
        bytesize=8,
        parity=parity,
        stopbits=1,
        rtscts=hard_flow,
        timeout=ANSWER_S,
        # With flow control the scope holds the line while it is busy, which
        # is as long as a setting takes.
        write_timeout=SETTING_S,
    )


class Link:
    """Lines of commands to the scope and back, on a serial port."""

    def __init__(
        self, port: str, baud: int, hard_flow: bool, parity: str = "N", eol: bytes = b"\n"
    ) -> None:
        self.port, self.baud = port, baud
        self._eol = eol
        try:
            self._serial = open_port(port, baud, hard_flow, parity)
        except ImportError as exc:
            raise ScopeError(
                "A serial port needs pyserial, which is not installed: "
                "pip install pyserial, and open the scope again."
            ) from exc
        except (OSError, ValueError) as exc:
            raise ScopeError(
                f"The serial port {port} could not be opened: {exc}. Check its name, and "
                "that no other program has it."
            ) from exc
        #: Long enough for a waveform at this speed, with as much again to spare.
        self._waveform_s = max(ANSWER_S, 2 * WAVEFORM_BITS / baud)

    def _fail(self, what: str, exc: Exception | None = None, hint: str = "") -> ScopeError:
        said = f": {exc}" if exc is not None else ""
        return ScopeError(
            f"The scope did not answer {what} on {self.port} at {self.baud} baud{said}. Check "
            "the cable, and that the speed, flow control, parity and end of line here are "
            f"what the scope has under Utility > Options > RS232 Setup.{hint}"
        )

    def write(self, command: str) -> None:
        try:
            self._serial.write(command.encode("ascii") + b"\n")
        except OSError as exc:  # pyserial's own errors are OSErrors
            raise self._fail(command, exc) from exc

    def ask(self, command: str, wait: float | None = None) -> str:
        """Ask, and wait for the answer: for ``wait`` seconds where the scope
        has other things to finish first."""
        self.write(command)
        return self.answer(command, wait)

    def answer(self, command: str, wait: float | None = None, hint: str = "") -> str:
        """The answer to what was asked last, waited for: for ``wait`` seconds
        where the scope has other things to finish first."""
        before = self._serial.timeout
        if wait is not None:
            self._serial.timeout = wait
        try:
            line = self._serial.read_until(self._eol)
        except OSError as exc:
            raise self._fail(command, exc, hint) from exc
        finally:
            self._serial.timeout = before
        if not line.endswith(self._eol):
            raise self._fail(command, hint=hint)
        return line.decode("ascii", "replace").strip()

    def ask_bytes(self, command: str) -> bytes:
        """The answer to a query that comes as a block: #, how many digits, how many bytes."""
        self.write(command)
        before = self._serial.timeout
        self._serial.timeout = self._waveform_s
        try:
            head = self._serial.read(2)
            if len(head) < 2:
                raise self._fail(command)
            if head[:1] != b"#" or not head[1:].isdigit():
                raise ScopeError(f"The scope answered {command} with something else: {head!r}.")
            length = int(self._serial.read(int(head[1:])))
            data = self._serial.read(length)
            self._serial.read_until(self._eol)  # the end of the line after it
        except (OSError, ValueError) as exc:
            raise self._fail(command, exc) from exc
        finally:
            self._serial.timeout = before
        if len(data) < length:
            raise self._fail(f"{command} in full")
        return data

    def clear(self) -> None:
        """Throw away whatever the scope sent that nobody asked for."""
        try:
            self._serial.reset_input_buffer()
        except OSError:
            pass

    def close(self) -> None:
        try:
            self._serial.close()
        except OSError:
            pass


class Scope:
    """One scope, from opening its port to letting go. Used from one thread."""

    def __init__(self, settings: Settings, clock=time.monotonic) -> None:
        self.settings = settings
        self.trigger = Trigger()
        self._clock = clock
        #: When it was last asked anything, stopped: see check_there.
        self._heard = 0.0
        self._link: Link | visa.VisaLink | None = None
        #: What the scope said it is, and how many channels that has.
        self.model = ""
        self.channels = 4
        #: Read as it is: the channels the scope is showing, and whether that has
        #: changed since pyscopegui was last told.
        self.shown: list[str] = []
        self.view_changed = False
        self.running = False
        #: (text, whether it is a warning), for whoever is listening.
        self.notes: list[tuple[str, bool]] = []
        #: Settings and a trigger asked for while it runs, applied between
        #: two looks. Set from another thread, which is safe for one reference.
        self.wanted: Settings | None = None
        self.wanted_trigger: Trigger | None = None
        #: Take the sweep waited for now, trigger or none. Set from another thread too.
        self.forced = False
        self._sent: dict[str, str] = {}
        #: What the scope said it has, when asked: command -> its answer.
        self.said: dict[str, str] = {}
        #: Found when it was last looked at or sent something, for whoever is
        #: listening: (differences, whether it was sent something). None once said.
        self.checked: tuple[dict[str, object], bool] | None = None
        self._said_reading = False
        #: Told what it is busy with, in a few words: everything here is slow.
        self.doing = lambda _text: None
        #: Whether something else has been asked for meanwhile -- Stop, Close
        #: -- which a set-up that takes half a minute gives way to.
        self.interrupted = lambda: False
        #: How the scope was acquiring before it was made to take single
        #: sweeps -- (stop after, running) -- to be put back when the run ends.
        self._before: tuple[str, bool] | None = None
        #: Read as it is: whether the screen has been read since the run began.
        self._read_once = False

    # --- opening ---------------------------------------------------------------------------
    def open(self) -> None:
        settings = self.settings
        if settings.usb:
            self._link = traced(visa.VisaLink(settings.usb_device, MAKER), "Tektronix USB")
            where = "USB"
            self.notes.append((f"On USB: {self._link.name}.", False))
        elif not settings.port:
            raise ScopeError(
                "No port to open. Put the serial port the scope is on in the Instrument "
                "pane: COM3, or /dev/ttyUSB0. Or choose USB."
            )
        else:
            self._link = traced(
                Link(
                    settings.port, settings.baud, settings.hard_flow, settings.parity, settings.eol
                ),
                f"Tektronix {settings.port}",
            )
            where = settings.port
        self._link.clear()
        # Answers with nothing in front of them, whatever the scope was left at.
        self._link.write("HEADER OFF")
        said = self._identify()
        self._heard = self._clock()
        parts = [part.strip() for part in said.split(",")]
        if len(parts) < 2 or "TEK" not in parts[0].upper():
            raise ScopeError(f"What answered on {where} is not this scope: {said!r}.")
        self.model = parts[1]
        self.channels = channels_of(self.model)
        self.notes.append((f"{parts[0]} {self.model}: {self.channels} channels.", False))
        if self.settings.as_is:
            # Before the first reading, which its channels are made for.
            self.read_view()
        if not re.match(r"T[DP]S ?[12]\d\d", self.model):
            self.notes.append(
                (
                    "This was written for the TDS200, TDS1000, TDS2000 and TPS2000 scopes, "
                    f"and a {self.model} may not understand all of it.",
                    True,
                )
            )

    def _identify(self) -> str:
        """Who the scope says it is: waited for, when it does not say at once.

        A scope that was sent a set-up a moment ago -- and closed before it
        had done it -- answers nothing until it has, and that can be most of a
        minute. Anything else it says first, an answer to something asked
        before, is not who it is.
        """
        link = self._link
        link.write("*IDN?")
        try:
            said = link.answer("*IDN?")
        except ScopeError:
            self.doing("waiting for the scope, which may still be busy")
            self.notes.append(
                (
                    "The scope did not answer at once. Waiting for it: it does not answer "
                    "while it is still busy with a set-up it was sent.",
                    False,
                )
            )
            said = link.answer("*IDN?", wait=BUSY_S, hint=BUSY_HINT)
        for _late in range(5):
            if "," in said:
                break
            said = link.answer("*IDN?", hint=BUSY_HINT)
        self.doing("")
        return said

    # --- running ---------------------------------------------------------------------------
    def start(self, settings: Settings, trigger: Trigger) -> None:
        self.settings, self.trigger = settings, trigger
        self._said_reading = False
        self._read_once = False
        self.running = True
        if settings.as_is:
            # Its knobs are for whoever is at the bench now: what it said before
            # is no guide to how it is set once it is set up from here again.
            self._sent.clear()
            self.said.clear()
            self.read_view()
            self.notes.append(("Reading what the scope shows, with nothing on it changed.", False))
            return
        # What it has already is not sent again, a setting at a time. It said how
        # it is set when it was opened, and is asked only what it has not said:
        # what is to be caught may be happening now, and asking takes seconds.
        wanted = setup(settings, trigger, self.channels)
        missing = [what for what in wanted if what not in self.said]
        if missing:
            self.doing("looking at how the scope is set")
            self._ask_back(missing)
            self.doing("")
        self._know_as_sent(wanted)
        # Changed at the bench since, perhaps: looked at once it is armed.
        look_after = settings.check and len(missing) < len(wanted)
        if not self._set_up():
            return  # given way to what was asked next
        if self._before is None:
            after = self._link.ask("ACQUIRE:STOPAFTER?")
            self._before = (after, self._link.ask("ACQUIRE:STATE?") in ("1", "RUN"))
        self._arm()
        if look_after and not self.interrupted():
            self._look_while_armed()

    def _look_while_armed(self) -> None:
        """See whether the scope was changed at the bench since it was last asked.
        If so the sweep it is taking is not the one the pane describes: it is
        given up, what was changed is sent again, and the scope armed again."""
        wanted = setup(self.settings, self.trigger, self.channels)
        self._look_again(list(wanted))
        if any(what not in self._sent for what in wanted):
            self._link.write("ACQUIRE:STATE STOP")
            if self._set_up():
                self._arm()
            return
        self.checked = (self._differences(), True)
        self.doing("waiting for a sweep")

    def _put_back(self) -> None:
        """Leave the scope acquiring as it was found.

        Taking sweeps has it stop after each one, and a scope left like that
        sits with a still screen and looks as if it has hung.
        """
        if self._before is None or self._link is None:
            return
        (after, was_running), self._before = self._before, None
        try:
            self._link.write(f"ACQUIRE:STOPAFTER {after or 'RUNSTOP'}")
            if was_running:
                self._link.write("ACQUIRE:STATE RUN")
        except ScopeError:
            pass  # it has gone, and there is nothing to put back

    def _set_up(self) -> bool:
        """Send whatever of the setup is not what was last sent, a setting at a time.

        Each is sent once the scope has done the one before, and says so:
        sent all at once, they queue in the scope, which takes most of a
        second over some, and it answers nothing else until it is through
        them. So what it is at can be said as it goes, and Stop or Close is
        not kept waiting for the rest. False if it gave way to one of them.
        """
        wanted = setup(self.settings, self.trigger, self.channels)
        for key in CHANNELS[: self.channels]:
            probe = f"{key}:PROBE"
            if probe in wanted and self._sent.get(probe) != wanted[probe]:
                # The scope moves what it has by the probe: that goes again after it.
                for moved in (f"{key}:SCALE", f"{key}:POSITION", "TRIGGER:MAIN:LEVEL"):
                    self._sent.pop(moved, None)
        changed = [(what, to) for what, to in wanted.items() if self._sent.get(what) != to]
        if not changed:
            self.checked = (self._differences(), True)
            return True
        began = time.monotonic()
        if len(changed) > 3:
            self.notes.append(
                (
                    f"Setting the scope up: {len(changed)} settings, one at a time, which it "
                    "takes up to a second over each.",
                    False,
                )
            )
        for number, (what, to) in enumerate(changed, start=1):
            if self.interrupted():
                self.doing("")
                return False
            self.doing(f"setting up the scope ({number} of {len(changed)})")
            self._link.write(f"{what} {to}")
            try:
                self._link.ask("*OPC?", wait=SETTING_S)
            except ScopeError as exc:
                raise ScopeError(f"Setting {what} to {to}: {exc}") from exc
            self._sent[what] = to
        # Asked back, all together, to say it has them: or which it would not take.
        # The trigger's too: what it says now is what a later look is held against.
        self._ask_back([what for what, _to in changed])
        found = self._differences()
        for what, _to in changed:
            if key_of(what) in found:
                # Sent again next time, rather than taken to be there.
                self._sent.pop(what, None)
        self.checked = (found, True)
        if len(changed) > 3:
            self.notes.append((f"Set up in {time.monotonic() - began:.1f} s.", False))
        return True

    def _differences(self) -> dict[str, object]:
        return differences(self.settings, self.trigger, self.said, self.channels)

    def _ask_back(self, commands: list[str]) -> None:
        """Ask how each of these is set, as few lines as it takes: the scope
        answers a line of questions together, and each line is a wait of its
        own over a serial port at a few thousand bytes a second."""
        for start in range(0, len(commands), ASKED_TOGETHER):
            part = commands[start : start + ASKED_TOGETHER]
            said = self._link.ask(";".join(f":{what}?" for what in part))
            answers = said.split(";")
            if len(answers) != len(part):
                # Not known which went unanswered: none of them is taken to be
                # known, and what they set is sent again rather than taken to be there.
                for what in part:
                    self.said.pop(what, None)
                self.notes.append(
                    (f"The scope answered {len(answers)} of {len(part)} questions: {said!r}.", True)
                )
                continue
            self.said.update(zip(part, (answer.strip() for answer in answers), strict=True))

    def _look_again(self, commands: list[str]) -> None:
        """Ask how each of these is set, and take one that is not as the scope
        last said to have been changed at the bench: it is sent again by the
        next set-up. Held against what the scope said, not what it was sent,
        which it may have rounded."""
        before = dict(self.said)
        self._ask_back(commands)
        for what in commands:
            if what not in self.said or self.said[what] != before.get(what):
                self._sent.pop(what, None)

    def _take_as_sent(self, wanted: dict[str, str]) -> None:
        """Ask the scope how each of these is set, and take what it has already
        to have been sent: only what it has otherwise is sent it."""
        self.doing("looking at how the scope is set")
        self._ask_back(list(wanted))
        self.doing("")
        self._sent.clear()
        self._know_as_sent(wanted)

    def _know_as_sent(self, wanted: dict[str, str]) -> None:
        """Take what the scope has said it has already to have been sent."""
        for what, to in wanted.items():
            if same(to, self.said.get(what, "")):
                self._sent[what] = to

    def look(self, settings: Settings, trigger: Trigger, everything: bool = False) -> None:
        """Ask the scope how it is set, and say where that is not as the pane has
        it: what would be sent it, or ``everything`` the pane could be set from.
        Each is slow, so it is no more than what is needed."""
        if everything:
            asked = list(read_back(self.channels))
        else:
            # The trigger's too, so that the first run need not ask.
            asked = [what for what in setup(settings, trigger, self.channels) if key_of(what)]
            asked += ["HORIZONTAL:MAIN:POSITION", *TRIGGER_COMMANDS]
        self.doing("looking at how the scope is set")
        self._look_again(asked)
        self.doing("")
        self._heard = self._clock()  # it has just answered: no need to ask who it is
        self.checked = (differences(settings, trigger, self.said, self.channels), False)

    def write(self, settings: Settings, trigger: Trigger) -> None:
        """Send the pane's settings: every one the scope does not have now,
        whatever was sent before."""
        self.settings, self.trigger = settings, trigger
        self._take_as_sent(setup(settings, trigger, self.channels))
        if self._set_up() and self.running:
            self._arm()
        self._heard = self._clock()

    def _arm(self) -> None:
        """Have the scope take one sweep and stop, which is its Single."""
        self._link.write("ACQUIRE:STOPAFTER SEQUENCE")
        self._link.write("ACQUIRE:STATE RUN")
        self.doing("waiting for a sweep")

    def stop(self) -> None:
        self.running = False
        self._put_back()
        self.doing("")
        self._heard = self._clock()

    def check_there(self) -> None:
        """ScopeError if it has been stopped a while and does not say who it is
        when asked. Running, it is never asked: it is answering already."""
        if self.running or self._link is None or self._clock() - self._heard < CHECK_S:
            return
        try:
            self._link.ask("*IDN?", wait=SETTING_S)
        except ScopeError as exc:
            raise ScopeError(
                "The Tektronix stopped answering and has been closed: it may have been "
                f"switched off or unplugged. Press Open once it is back. ({exc})"
            ) from exc
        self._heard = self._clock()

    def poll(self) -> Block | None:
        """The next sweep, if the scope has one."""
        if self.wanted is not None or self.wanted_trigger is not None:
            settings, self.wanted = self.wanted or self.settings, None
            trigger, self.wanted_trigger = self.wanted_trigger or self.trigger, None
            self.settings, self.trigger = settings, trigger
            if not settings.as_is:
                # The sweep waited for is given up first: the scope does not say
                # it has done a setting until a sweep it is taking is in, which
                # in Normal with nothing to trigger on is never.
                self._link.write("ACQUIRE:STATE STOP")
                if self._set_up():
                    self._arm()
            return None
        if self.settings.as_is:
            if self._read_once and not self.trigger.auto:
                # One reading was asked for and has been taken: a second,
                # begun before the stop arrives, would hold the scope for
                # seconds to no purpose.
                return None
            block = self._read()
            self._read_once = True
            return block
        if self._link.ask("ACQUIRE:STATE?") != "0":
            # Still waiting for its trigger, or still averaging. Forced, it is told
            # at each look until it has its sweep: it takes no notice until it has
            # what goes before the trigger, and an average wants one for each sweep.
            if self.forced:
                self._link.write("TRIGGER FORCE")
            return None
        block = self._read()
        self.forced = False
        self._arm()
        return block

    def read_view(self) -> None:
        """Which channels the scope is showing: read as it is, they are the ones read.
        Asked in one line: a channel that is off has no waveform to send."""
        keys = CHANNELS[: self.channels]
        self._ask_back([f"SELECT:{key}" for key in keys])
        shown = [key for key in keys if self.said[f"SELECT:{key}"] in ("1", "ON")]
        if shown != self.shown:
            self.view_changed = True
        self.shown = shown

    def _read(self) -> Block:
        """A sweep of every channel read. Read as it is, a scope that is running
        is stopped while its channels are read, so that they are all of the one
        sweep, and set running again."""
        if not self.settings.as_is or self._link.ask("ACQUIRE:STATE?") in ("0", "STOP"):
            return self._read_channels()
        self._link.write("ACQUIRE:STATE STOP")
        try:
            return self._read_channels()
        finally:
            self._link.write("ACQUIRE:STATE RUN")

    def _read_channels(self) -> Block:
        settings, link = self.settings, self._link
        data: dict[str, np.ndarray] = {}
        rate, at = 0.0, None
        link.write("DATA:ENCDG RIBINARY")
        link.write("DATA:WIDTH 1")
        link.write("DATA:START 1")
        link.write(f"DATA:STOP {POINTS}")
        keys = settings.keys(self.channels)
        if settings.as_is:
            # Read as it is, the channels are the ones the scope is showing, now.
            self.read_view()
            keys = self.shown
        for number, key in enumerate(keys, start=1):
            self.doing(
                f"reading {key} ({number} of {len(keys)})" if len(keys) > 1 else f"reading {key}"
            )
            link.write(f"DATA:SOURCE {key}")
            # What the waveform is, asked in one line rather than five.
            self._ask_back([f"WFMPRE:{what}" for what in WAVEFORM])
            try:
                x_step, x_zero, x_offset, y_step, y_offset = (
                    float(self.said[f"WFMPRE:{what}"]) for what in WAVEFORM
                )
            except ValueError as exc:
                raise ScopeError(f"The scope described {key}'s waveform oddly: {exc}.") from exc
            if x_step <= 0:
                raise ScopeError(f"The scope described {key}'s waveform oddly: a step of {x_step}.")
            if not settings.as_is:
                # Volts at the probe's tip; amps, through a current probe.
                # Read as it is, what the scope has is all there is to go on.
                y_step *= settings.probe[key].from_scope
            raw = np.frombuffer(link.ask_bytes("CURVE?"), dtype=np.int8).astype(np.float32)
            data[key] = (raw - np.float32(y_offset)) * np.float32(y_step)
            rate = 1.0 / x_step
            # Nought on the scope's time axis is its trigger.
            at = round(x_offset - x_zero / x_step)
        shortest = min((len(samples) for samples in data.values()), default=0)
        if not shortest:
            raise ScopeError(
                "The scope is showing none of its channels, so there was nothing to read."
            )
        data = {key: samples[:shortest] for key, samples in data.items()}
        if not self._said_reading:
            self._said_reading = True
            self.notes.append(
                (f"Sweeps of {shortest} points at {rate:,.0f} a second, from each channel.", False)
            )
        trigger = self.trigger
        if settings.as_is:
            # Whatever the scope triggered on is its own business: where, it says.
            if at is None or not 0 <= at < shortest:
                return Block(0, rate, data, sweep=True)
            return Block(0, rate, data, sweep=True, trigger=at, triggered=True)
        if trigger.source not in data or at is None or not 0 <= at < shortest:
            return Block(0, rate, data, sweep=True)
        triggered = not (trigger.auto or self.forced) or crossed(
            data[trigger.source], at, trigger.level, trigger.rising
        )
        return Block(0, rate, data, sweep=True, trigger=at, triggered=triggered)

    def close(self) -> None:
        self._put_back()
        if self._link is not None:
            self._link.close()
        self._link = None
        self.running = False


class _Reader(QThread):
    """The thread that owns the port, from opening it to closing it."""

    #: The run it belongs to, and the block.
    block = Signal(int, object)
    note = Signal(str)
    warning = Signal(str)
    failed = Signal(str)
    #: How many channels the scope that answered has.
    opened = Signal(int)
    #: What the scope is busy with at this moment.
    doing = Signal(str)
    started_run = Signal(int)
    stopped_run = Signal(int)
    #: Read as it is, the scope is showing other channels than it was.
    view_changed = Signal()
    #: See Instrument.checked and Instrument.settings_read.
    checked = Signal(object, bool)
    read = Signal(object)

    def __init__(self, scope: Scope, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._scope = scope
        self._asked: queue.SimpleQueue = queue.SimpleQueue()
        scope.doing = self._doing
        # Something asked for while the scope is being set up is not kept waiting.
        scope.interrupted = lambda: not self._asked.empty()

    def _doing(self, text: str) -> None:
        # What was noted on the way is said first: it is about what led to this.
        self._say()
        self.doing.emit(text)

    def ask(self, *command) -> None:
        """("start", settings, run, trigger), ("stop",) or ("close",): done in the
        order asked. And without stopping a run: ("look", settings, trigger) to
        compare the scope with them, ("read", settings) to read the pane's
        settings from it, ("write", settings, trigger) to send it them all."""
        self._asked.put(command)

    def _say(self) -> None:
        notes, self._scope.notes = self._scope.notes, []
        for text, is_warning in notes:
            (self.warning if is_warning else self.note).emit(text)
        if self._scope.checked is not None:
            found, sent = self._scope.checked
            self._scope.checked = None
            self.checked.emit(found, sent)
        if self._scope.view_changed:
            self._scope.view_changed = False
            self.view_changed.emit()

    def run(self) -> None:
        scope = self._scope
        run = 0
        try:
            scope.open()
            self._say()
            self.opened.emit(scope.channels)
            while True:
                try:
                    command = self._asked.get(timeout=POLL_S if scope.running else IDLE_S)
                except queue.Empty:
                    command = None
                if command is None:
                    scope.check_there()
                if command is not None:
                    if command[0] == "close":
                        break
                    if command[0] in ("look", "read", "write"):
                        self._settings_asked(command)
                        self._say()
                        continue
                    was_running = scope.running
                    scope.stop()
                    if was_running:
                        self.stopped_run.emit(run)
                    if command[0] == "start":
                        run = command[2]
                        scope.start(command[1], command[3])
                        self._say()
                        self.started_run.emit(run)
                    continue
                if scope.running:
                    block = scope.poll()
                    if block is not None:
                        self.block.emit(run, block)
                    self._say()
        except ScopeError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:  # report, never die: nothing else would say why
            self.failed.emit(f"Tektronix scope: {type(exc).__name__}: {exc}")
        finally:
            self._say()
            scope.close()

    def _settings_asked(self, command: tuple) -> None:
        scope = self._scope
        if command[0] == "look":
            scope.look(command[1], command[2])
        elif command[0] == "read":
            scope.look(command[1], scope.trigger, everything=True)
            scope.checked = None  # what was read is about to be the pane's
            self.read.emit(as_set(scope.said, command[1]))
        else:
            scope.write(command[1], command[2])


class Tektronix2000(Instrument):
    SETTINGS = SETTINGS
    SAYS_TAKEN = True

    def __init__(self, parent: QObject | None = None, options: dict | None = None) -> None:
        super().__init__(parent)
        self.settings = Settings(options)
        self._options = dict(options) if isinstance(options, dict) else {}
        self._reader: _Reader | None = None
        self._scope: Scope | None = None
        self._is_open = False
        self._running = False
        #: Which run the blocks that count belong to: one more at each start.
        self._run = 0
        self._trigger = Trigger()
        #: How many channels the scope has, once one has answered.
        self._channels = 4
        #: The rate of the last sweep, which follows from the scope's timebase.
        self._sweep_rate = 0.0

    def settings_offered(self) -> tuple[Setting, ...]:
        return make_settings(self._channels)

    @property
    def sweeps(self) -> bool:
        return True

    @property
    def reads_as_is(self) -> bool:
        return self.settings.as_is

    def diagnostics(self) -> list[str]:
        """How it is reached, how it is read, and what answered."""
        settings = self.settings
        if settings.usb:
            where = f"USB, {settings.usb_device or 'the first Tektronix found'}"
        else:
            flow = "hard flagging" if settings.hard_flow else "no flow control"
            where = (
                f"serial port {settings.port or 'not chosen'}, {settings.baud} baud, {flow}, "
                f"parity {settings.parity}, end of line {settings.eol!r}"
            )
        scope = self._scope
        said = "not opened"
        if scope is not None and scope.model:
            said = f"{scope.model}, {scope.channels} channels"
        reading = "as it is" if settings.as_is else "set up from here"
        return [f"connection: {where}", f"scope: {said}; read {reading}"]

    def set_trigger(
        self,
        source: str | None,
        level: float,
        rising: bool,
        position: float,
        auto: bool,
        condition=None,
    ) -> None:
        # A rising or a falling edge, for now: the scope's own kinds are still to come.
        wanted = Trigger(source, level, rising, position, auto)
        if wanted == self._trigger:
            return
        self._trigger = wanted
        if self._running and self._scope is not None:
            self._scope.wanted_trigger = wanted

    def set(self, key: str, value: object) -> None:
        self._options[key] = value
        self.settings = Settings(self._options)
        if key == CHECK:
            return  # for the next run: nothing to send, and no sweep to give up
        if self._running and self._scope is not None:
            self._scope.wanted = self.settings
        elif key == "read" and self._is_open and self.keeps_settings:
            # Set up from here now: whether it is as the pane says.
            self._reader.ask("look", self.settings, self._trigger)

    @property
    def keeps_settings(self) -> bool:
        return not self.settings.as_is

    def keeps(self, key: str) -> bool:
        return self.keeps_settings and key in KEPT

    def read_settings(self) -> None:
        if self._is_open and self.keeps_settings:
            self._reader.ask("read", self.settings)

    def write_settings(self) -> None:
        if self._is_open and self.keeps_settings:
            self._reader.ask("write", self.settings, self._trigger)

    def channels(self) -> list[Channel]:
        settings = self.settings
        return [
            Channel(
                key,
                key,
                unit="V" if settings.as_is else settings.probe[key].unit,
                # Read as it is, the scope's scale is its own and not known here.
                full_scale=0.0 if settings.as_is else settings.scale[key] * UP / 2,
                # The offset moves nought up the screen: the middle is minus it.
                middle=0.0 if settings.as_is else -settings.offset[key],
                detail=self._detail(key),
                group=f"Channel {key[2:]}",
                colour=COLOURS.get(key, ""),
                scale=""
                if settings.as_is
                else probes.scale_and_range(
                    settings.scale[key], settings.scale[key] * UP / 2, settings.probe[key].unit
                ),
            )
            for key in (
                (list(self._scope.shown) if self._scope is not None else [])
                if settings.as_is
                else settings.keys(self._channels)
            )
        ]

    def _detail(self, key: str) -> str:
        settings = self.settings
        if settings.as_is:
            return AS_SET
        probe = settings.probe[key]
        said = (
            f"{probes.per_division(settings.scale[key], probe.unit)}, {probe.label()}, "
            f"{settings.coupling[key]}"
        )
        if settings.limit[key]:
            said += ", 20 MHz"
        if settings.offset[key]:
            said += f", offset {settings.offset[key]:g} {probe.unit}"
        return said

    @property
    def rate(self) -> float:
        return self._sweep_rate or POINTS / (ACROSS * self.settings.time_div)

    @property
    def is_open(self) -> bool:
        return self._is_open

    @property
    def running(self) -> bool:
        return self._running

    # --- opening and closing ---------------------------------------------------------------
    def open(self) -> None:
        if self._reader is not None and self._reader.isRunning():
            return
        self._scope = Scope(self.settings)
        reader = _Reader(self._scope, self)
        reader.block.connect(self._on_block)
        reader.note.connect(self.note)
        reader.warning.connect(self.warning)
        reader.failed.connect(self.error)
        reader.opened.connect(self._on_opened)
        reader.doing.connect(self.activity)
        reader.started_run.connect(self._on_started)
        reader.stopped_run.connect(self._on_stopped)
        reader.view_changed.connect(self._on_view_changed)
        reader.checked.connect(self.checked)
        reader.read.connect(self.settings_read)
        reader.finished.connect(self._on_finished)
        self._reader = reader
        reader.start()
        if self.keeps_settings:
            # Once it is open: whether it is set as the pane says.
            reader.ask("look", self.settings, self._trigger)

    def close(self) -> None:
        if self._reader is None:
            return
        self._reader.ask("close")
        # A waveform that is on its way cannot be interrupted, and at the
        # slowest speed the scope has it is most of a minute.
        self._reader.wait(int(2 * WAVEFORM_BITS / self.settings.baud * 1000) + 10_000)

    @property
    def model(self) -> str:
        return self._scope.model if self._scope is not None else ""

    def _on_view_changed(self) -> None:
        if self.settings.as_is:
            self.channels_changed.emit()

    def _on_opened(self, channels: int) -> None:
        self._is_open = True
        self._channels = channels
        self.opened_changed.emit(True)

    def _on_finished(self) -> None:
        """The thread has gone: the port is closed, however that came about."""
        was_running, was_open = self._running, self._is_open
        self._running = self._is_open = False
        if was_running:
            self.state_changed.emit(False)
        if was_open:
            self.note.emit("Tektronix scope closed.")
        self.opened_changed.emit(False)

    # --- running ---------------------------------------------------------------------------
    def start(self) -> None:
        if self._running:
            return
        self.open()
        self._run += 1
        self._running = True
        self._sweep_rate = 0.0
        # Nothing asked for before now is still waiting: this start carries it all.
        self._scope.wanted = self._scope.wanted_trigger = None
        self._scope.forced = False
        self._reader.ask("start", self.settings, self._run, self._trigger)

    def stop(self) -> None:
        if not self._running or self._reader is None:
            return
        self._running = False
        self._reader.ask("stop")
        self.state_changed.emit(False)

    @property
    def can_force(self) -> bool:
        return self._running and self._scope is not None and not self.settings.as_is

    def force_trigger(self) -> None:
        if self.can_force:
            self._scope.forced = True

    def _on_block(self, run: int, block: Block) -> None:
        if run == self._run and self._running:
            self._sweep_rate = block.rate
            self.block.emit(block)

    def _on_started(self, run: int) -> None:
        if run == self._run:
            self.state_changed.emit(True)

    def _on_stopped(self, run: int) -> None:
        if run == self._run and self._running:
            self._running = False
            self.state_changed.emit(False)
