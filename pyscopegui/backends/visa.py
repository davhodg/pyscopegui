# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 davhodg
"""Instruments on USB, through a VISA library: which are plugged in, and talking to one.

A scope on USB speaks the same commands as it does on a network or a serial
port, so each back end keeps its commands and takes its link from here. What
differs from one maker to the next -- how its instruments are known on the
bus, where a VISA library comes from, what to check when none is found, and
the error it raises -- is a Maker.

pyvisa is imported only when a scope is opened on USB, so that nothing else
needs it. It needs a VISA library to go through, and two are looked in, in
turn: the one installed on the computer, if there is one -- National
Instruments' or Keysight's, or one a scope maker installs with its own
software -- and then pyvisa-py, which comes with pyscopegui and reaches a scope
through libusb. On Linux and macOS that needs nothing installed; on Windows it
needs the scope given the WinUSB driver, with Zadig, as the help says.
"""

from __future__ import annotations

import sys
import warnings
from dataclasses import dataclass

#: What a VISA library is asked to list: every instrument on USB.
USB_QUERY = "USB?*INSTR"
#: The VISA libraries looked in, in turn: the one installed on the computer,
#: as pyvisa finds it, and then pyvisa-py.
INSTALLED, PYVISA_PY = "", "@py"
LIBRARIES = (INSTALLED, PYVISA_PY)


def driver_hint(platform: str | None = None) -> str:
    """What else to check, on this system, when no scope is found on USB."""
    platform = sys.platform if platform is None else platform
    if platform == "win32":
        return (
            " Without the maker's own software, Windows needs the scope given the WinUSB "
            "driver, once, with Zadig: see the help."
        )
    if platform.startswith("linux"):
        return " Linux needs a udev rule to let you open the scope: see the help."
    return ""


@dataclass(frozen=True)
class Maker:
    """What is said, and looked for, about one maker's instruments on USB."""

    #: As said in a message: "Rigol", "Tektronix".
    name: str
    #: How its instruments are known on the bus: its USB vendor id, as a VISA
    #: library writes it in hex and in decimal.
    marks: tuple[str, ...]
    #: Where a VISA library comes from, said when there is none.
    library: str
    #: What to check when none of its instruments is found.
    check: str
    #: What the back end raises: its own error, said in words in the Event Log.
    error: type[Exception]
    #: Seconds to wait for an answer.
    answer_s: float
    #: The most to ask for in one read through pyvisa-py, or 0 for pyvisa's
    #: own. Some scopes do not answer a USB read asking for more than their
    #: own buffer holds, which their maker's driver never asks for.
    pyvisa_py_chunk: int = 0

    def owns(self, name: str) -> bool:
        return any(mark in name.upper() for mark in self.marks)


def open_visa(library: str = INSTALLED):
    """A VISA library's list of what is plugged in: the one installed on the
    computer, or pyvisa-py. ImportError where pyvisa, or pyvisa-py, is not
    installed; whatever the library raises where there is no library."""
    import pyvisa  # here, so that a scope on a network or a serial port does not need it

    if library != PYVISA_PY:
        return pyvisa.ResourceManager(library)
    import pyvisa_py  # noqa: F401 -- ImportError here, rather than pyvisa's own words

    _libusb_for_pyusb()
    with warnings.catch_warnings():
        # Its network discovery, which USB does not use, asks for more packages.
        warnings.simplefilter("ignore")
        return pyvisa.ResourceManager(library)


def _libusb_for_pyusb() -> None:
    """libusb-package's own libusb, handed to pyusb, which keeps the first it
    loads: where that package is not installed -- Windows on ARM64 -- pyusb
    looks for one installed on the computer instead."""
    try:
        import libusb_package
        import usb.backend.libusb1
    except ImportError:
        return
    try:
        usb.backend.libusb1.get_backend(find_library=libusb_package.find_library)
    except Exception:  # pyusb then looks for itself, and says so if it finds none
        pass


def is_pyvisa_py(manager) -> bool:
    """Whether a VISA library is pyvisa-py: asked for by name, or what pyvisa
    itself falls back to where the computer has no other."""
    return type(getattr(manager, "visalib", None)).__module__.split(".")[0] == "pyvisa_py"


def listed_by(manager) -> tuple[str, ...]:
    """What a VISA library lists on USB: nothing where it cannot say."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            return tuple(manager.list_resources(USB_QUERY))
    except Exception:
        return ()


def plugged_in(maker: Maker) -> list[tuple[str, str]]:
    """The maker's instruments on USB now, as (serial number, what to call it in a list).

    Nothing where there is no VISA library, or none plugged in: the list is
    then only "first found", and opening says what is wrong.
    """
    listed: list[str] = []
    asked_pyvisa_py = False
    for library in LIBRARIES:
        if library == PYVISA_PY and asked_pyvisa_py:
            break
        try:
            manager = open_visa(library)
        except Exception:  # no pyvisa, or no library: opening it says so
            continue
        asked_pyvisa_py = asked_pyvisa_py or is_pyvisa_py(manager)
        try:
            listed += [name for name in listed_by(manager) if name not in listed]
        finally:
            try:
                manager.close()
            except Exception:
                pass
    found = []
    for name in listed:
        if not maker.owns(name):
            continue
        # USB0::0x1AB1::0x04CE::DS1ZA000000000::INSTR: the fourth part is the serial number.
        parts = name.split("::")
        serial = parts[3] if len(parts) > 3 else name
        found.append((serial, f"{serial}   {name}"))
    return found


def find(listed: tuple[str, ...], wanted: str, maker: Maker) -> str | None:
    """Which of the USB instruments a VISA library lists is the one asked for.

    ``wanted`` is a serial number or any other part of the name, or the whole
    of it; empty is the first one of the maker's.
    """
    if wanted:
        return next((name for name in listed if wanted.upper() in name.upper()), None)
    return next((name for name in listed if maker.owns(name)), None)


class VisaLink:
    """Lines of commands to the scope and back, over USB, through a VISA library."""

    def __init__(self, wanted: str, maker: Maker) -> None:
        self._maker = maker
        error = maker.error
        name, seen = self._find(wanted)
        if name is None:
            found = ", ".join(seen) if seen else "nothing"
            asked = f"matching {wanted!r}" if wanted else f"of {maker.name}'s"
            raise error(
                f"No scope {asked} was found on USB: the VISA libraries list {found}. "
                f"{maker.check}{driver_hint()}"
            )
        try:
            self._instrument = self._manager.open_resource(name)
            self._instrument.timeout = int(maker.answer_s * 1000)
            if maker.pyvisa_py_chunk and is_pyvisa_py(self._manager):
                self._instrument.chunk_size = maker.pyvisa_py_chunk
            self._instrument.write_termination = "\n"
            # None, so that a read ends where the scope says the message ends and
            # not at the first byte of a waveform that happens to be a new line.
            self._instrument.read_termination = None
        except error:
            self.close()
            raise
        except Exception as exc:
            self.close()
            raise error(f"The scope on USB could not be opened: {exc}.") from exc
        self.name = name

    def _find(self, wanted: str) -> tuple[str | None, list[str]]:
        """The scope asked for, in the first VISA library that lists it, which is
        kept open; and everything the libraries listed, for saying so where none
        did."""
        error = self._maker.error
        seen: list[str] = []
        missing: ImportError | None = None
        failed: Exception | None = None
        opened = asked_pyvisa_py = False
        for library in LIBRARIES:
            if library == PYVISA_PY and asked_pyvisa_py:
                break  # pyvisa fell back to it already, where nothing else is installed
            try:
                manager = open_visa(library)
            except ImportError as exc:
                missing = missing or exc
                continue
            except Exception as exc:  # each VISA library fails in its own way
                failed = failed or exc
                continue
            opened = True
            asked_pyvisa_py = asked_pyvisa_py or is_pyvisa_py(manager)
            listed = listed_by(manager)
            if (name := find(listed, wanted, self._maker)) is not None:
                self._manager = manager
                return name, seen
            seen += [found for found in listed if found not in seen]
            try:
                manager.close()
            except Exception:
                pass
        if opened:
            return None, seen
        if failed is not None:
            raise error(
                f"No VISA library was found for USB: {str(failed).rstrip('.')}. "
                f"{self._maker.library}"
            ) from failed
        raise error(
            "USB needs pyvisa and pyvisa-py, which are not installed: pip install pyvisa "
            "pyvisa-py, and open the scope again."
        ) from missing

    def write(self, command: str) -> None:
        try:
            self._instrument.write(command)
        except Exception as exc:
            raise self._maker.error(f"The scope stopped answering on USB: {exc}.") from exc

    def ask(self, command: str, wait: float | None = None) -> str:
        """Ask, and wait for the answer: for ``wait`` seconds where the scope
        has other things to finish first."""
        if wait is None:
            try:
                return self._instrument.query(command).strip()
            except Exception as exc:
                raise self._fail(command, exc) from exc
        self.write(command)
        return self.answer(command, wait)

    def answer(self, command: str, wait: float | None = None, hint: str = "") -> str:
        """The answer to what was asked last, waited for: for ``wait`` seconds
        where the scope has other things to finish first."""
        before = self._instrument.timeout
        if wait is not None:
            self._instrument.timeout = int(wait * 1000)
        try:
            return bytes(self._instrument.read_raw()).decode("ascii", "replace").strip()
        except Exception as exc:
            raise self._fail(command, exc, hint) from exc
        finally:
            self._instrument.timeout = before

    def ask_bytes(self, command: str) -> bytes:
        """The answer to a query that comes as a block: #, how many digits, how many bytes."""
        error = self._maker.error
        try:
            self._instrument.write(command)
            data = bytes(self._instrument.read_raw())
            if len(data) < 2 or data[:1] != b"#" or not data[1:2].isdigit():
                raise error(f"The scope answered {command} with something else: {data[:8]!r}.")
            digits = int(data[1:2])
            length = int(data[2 : 2 + digits])
            # A long block arrives in more than one piece.
            while len(data) < 2 + digits + length:
                data += bytes(self._instrument.read_raw())
        except error:
            raise
        except Exception as exc:
            raise self._fail(command, exc) from exc
        return data[2 + digits : 2 + digits + length]

    def clear(self) -> None:
        """Throw away whatever the scope had ready that nobody asked for."""
        try:
            self._instrument.clear()
        except Exception:  # not every library, or every scope, has it
            pass

    def _fail(self, command: str, exc: Exception, hint: str = "") -> Exception:
        return self._maker.error(f"The scope did not answer {command} on USB: {exc}.{hint}")

    def close(self) -> None:
        for closing in (getattr(self, "_instrument", None), getattr(self, "_manager", None)):
            try:
                if closing is not None:
                    closing.close()
            except Exception:  # nothing to be done about a library that will not let go
                pass
