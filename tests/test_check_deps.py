# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 davhodg
"""What the launchers ask on every start: whether .venv has what pyproject.toml asks for."""

import importlib.util
import tomllib
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("check_deps", PROJECT / "build" / "check_deps.py")
check_deps = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_deps)

LIBUSB = "libusb-package>=1.0.26; sys_platform != 'win32' or platform_machine != 'ARM64'"


@pytest.mark.parametrize(
    ("platform", "machine", "applies"),
    [
        ("win32", "AMD64", True),
        ("win32", "ARM64", False),
        ("linux", "x86_64", True),
        ("linux", "aarch64", True),
        ("darwin", "arm64", True),
    ],
)
def test_libusb_is_wanted_everywhere_it_is_published(platform, machine, applies):
    assert check_deps.wanted(LIBUSB, platform, machine) is applies


def test_a_marker_on_the_system_alone_still_works():
    assert check_deps.wanted("msgpack>=1.0; sys_platform == 'win32'", "win32", "AMD64")
    assert not check_deps.wanted("msgpack>=1.0; sys_platform == 'win32'", "linux", "x86_64")
    assert check_deps.wanted("numpy>=1.26", "linux", "x86_64")


def test_a_marker_it_does_not_understand_is_taken_as_not_applying():
    assert not check_deps.wanted('x; python_version >= "3.12"', "linux", "x86_64")


def test_every_marker_in_pyproject_is_understood():
    """One it cannot read would never be offered: the window would not open."""
    data = tomllib.loads((PROJECT / "pyproject.toml").read_text(encoding="utf-8"))
    for requirement in data["project"]["dependencies"]:
        if ";" in requirement:
            marker = requirement.partition(";")[2]
            for either in marker.split(" or "):
                for term in either.split(" and "):
                    check_deps._holds(term.strip(), {"sys_platform": "", "platform_machine": ""})
