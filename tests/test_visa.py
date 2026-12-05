# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 davhodg
"""A scope on USB: through the VISA library installed on the computer, or pyvisa-py."""

import warnings

import pytest

from pyscopegui.backends import visa


class Error(Exception):
    pass


MAKER = visa.Maker("Rigol", ("0X1AB1",), "Install one.", "Check the cable.", Error, 1.0)
RIGOL = "USB0::0x1AB1::0x04CE::DS1ZA1::INSTR"
OTHER = "USB0::0x0957::0x1796::MY1::INSTR"


class Library:
    def __init__(self, *listed):
        self.listed = listed
        self.closed = False

    def list_resources(self, _query):
        return self.listed

    def open_resource(self, name):
        return Instrument(name)

    def close(self):
        self.closed = True


class Instrument:
    def __init__(self, name):
        self.name = name

    def close(self):
        pass


def libraries(monkeypatch, **by_name):
    """Each VISA library as it is to be found: a Library, or what opening it raises."""

    def open_visa(library=visa.INSTALLED):
        found = by_name.get("pyvisa_py" if library == visa.PYVISA_PY else "installed")
        if isinstance(found, Exception):
            raise found
        return found

    monkeypatch.setattr(visa, "open_visa", open_visa)


def test_the_installed_library_is_looked_in_first(monkeypatch):
    installed, own = Library(RIGOL), Library(RIGOL)
    libraries(monkeypatch, installed=installed, pyvisa_py=own)
    link = visa.VisaLink("", MAKER)
    assert link.name == RIGOL and link._manager is installed


def test_pyvisa_py_finds_a_scope_the_installed_library_does_not_list(monkeypatch):
    """A scope given WinUSB is not the installed library's to list."""
    installed, own = Library(OTHER), Library(RIGOL)
    libraries(monkeypatch, installed=installed, pyvisa_py=own)
    link = visa.VisaLink("", MAKER)
    assert link._manager is own and installed.closed


def test_with_no_library_installed_pyvisa_py_is_used(monkeypatch):
    own = Library(RIGOL)
    libraries(
        monkeypatch, installed=OSError("Could not locate a VISA implementation"), pyvisa_py=own
    )
    assert visa.VisaLink("", MAKER)._manager is own


def test_what_both_list_is_said_once_where_neither_has_the_scope(monkeypatch):
    libraries(monkeypatch, installed=Library(OTHER), pyvisa_py=Library(OTHER))
    with pytest.raises(Error, match=r"list USB0::0x0957::0x1796::MY1::INSTR\. Check") as said:
        visa.VisaLink("", MAKER)
    assert str(said.value).count(OTHER) == 1


def test_the_list_to_choose_from_is_of_both(monkeypatch):
    second = "USB0::0x1AB1::0x04CE::DS1ZA2::INSTR"
    libraries(monkeypatch, installed=Library(RIGOL), pyvisa_py=Library(RIGOL, second))
    assert [serial for serial, _ in visa.plugged_in(MAKER)] == ["DS1ZA1", "DS1ZA2"]


def test_without_pyvisa_it_says_what_to_install(monkeypatch):
    missing = ImportError("No module named 'pyvisa'")
    libraries(monkeypatch, installed=missing, pyvisa_py=missing)
    with pytest.raises(Error, match="pip install pyvisa pyvisa-py"):
        visa.VisaLink("", MAKER)


def test_each_system_is_told_what_it_needs_for_pyvisa_py():
    assert "Zadig" in visa.driver_hint("win32")
    assert "udev" in visa.driver_hint("linux")
    assert visa.driver_hint("darwin") == "", "nothing to install on macOS"


def test_pyvisa_py_opens_quietly():
    """Its network discovery asks for packages that USB does not need."""
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        manager = visa.open_visa(visa.PYVISA_PY)
        try:
            visa.listed_by(manager)
        finally:
            manager.close()


class PyvisaPy:
    """What a pyvisa-py manager's visalib is, as far as is_pyvisa_py looks."""


PyvisaPy.__module__ = "pyvisa_py.highlevel"


class ChunkedInstrument(Instrument):
    chunk_size = 20 * 1024
    timeout = 0


class OwnLibrary(Library):
    """pyvisa-py, however it was reached: by name, or as pyvisa's fallback."""

    visalib = PyvisaPy()

    def open_resource(self, name):
        return ChunkedInstrument(name)


SMALL = visa.Maker("Rigol", ("0X1AB1",), "", "", Error, 1.0, pyvisa_py_chunk=500)


def test_through_pyvisa_py_a_scope_is_read_in_pieces_it_answers(monkeypatch):
    """A DS1000Z answers no USB read asking for more than 512 bytes."""
    libraries(monkeypatch, installed=OSError("none"), pyvisa_py=OwnLibrary(RIGOL))
    assert visa.VisaLink("", SMALL)._instrument.chunk_size == 500


def test_pyvisas_own_fallback_is_known_for_pyvisa_py_and_not_asked_again(monkeypatch):
    """With nothing else installed, pyvisa's default is pyvisa-py already."""
    asked = []
    own = OwnLibrary(OTHER)

    def open_visa(library=visa.INSTALLED):
        asked.append(library)
        return own

    monkeypatch.setattr(visa, "open_visa", open_visa)
    with pytest.raises(Error):
        visa.VisaLink("", SMALL)
    assert asked == [visa.INSTALLED]
    asked.clear()
    assert visa.plugged_in(SMALL) == []
    assert asked == [visa.INSTALLED]


def test_another_library_keeps_pyvisas_own_pieces(monkeypatch):
    class Installed(Library):
        def open_resource(self, name):
            return ChunkedInstrument(name)

    libraries(monkeypatch, installed=Installed(RIGOL), pyvisa_py=OwnLibrary(RIGOL))
    assert visa.VisaLink("", SMALL)._instrument.chunk_size == 20 * 1024
