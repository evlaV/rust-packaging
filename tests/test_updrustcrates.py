"""
Tests for holo-updrustcrates.

They use data/crate, with cargo and curl faked, so they run offline.
"""

import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from holo_rust import make_pkgbuild, updrustcrates
from holo_rust.make_pkgbuild import SECTION_END, SECTION_START

DATA = os.path.join(os.path.dirname(__file__), "data", "crate")
TARGET = os.path.join(DATA, "demo")
OLD = f"{SECTION_START}\nold\n{SECTION_END}\n"
EMPTY = f"{SECTION_START}\n{SECTION_END}\n"


def fake_curl(cmd, **kwargs):
    """Fake curl: write the URL to the file instead of downloading it"""
    with open(cmd[cmd.index("-o") + 1], "w", encoding="utf-8") as fp:
        fp.write(f"fake download of {cmd[-1]}")


class SplitRustCratesTest(unittest.TestCase):
    def test_split(self):
        text = f"before\n{OLD}after\n"
        self.assertEqual(updrustcrates.split_rust_crates(text), ("before\n", "after\n"))

    def test_marker_in_comment(self):
        # Only markers at the start of a line count
        text = f"# see {SECTION_START}\n{OLD}"
        self.assertEqual(
            updrustcrates.split_rust_crates(text), (f"# see {SECTION_START}\n", "")
        )

    def test_malformed(self):
        cases = {
            "no markers": "before\n",
            "missing end": f"{SECTION_START}\n",
            "missing start": f"{SECTION_END}\n",
            "duplicate": OLD + OLD,
            "wrong order": f"{SECTION_END}\n{SECTION_START}\n",
        }
        for name, text in cases.items():
            with self.subTest(name), self.assertRaises(ValueError):
                updrustcrates.split_rust_crates(text)


class UpdateRustCratesTest(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(DATA, "expected.PKGBUILD"), encoding="utf-8") as fp:
            self.expected = fp.read()
        # expected.PKGBUILD without its rust_crates section
        self.head = self.expected[: self.expected.index(SECTION_START)]

        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.pkgbuild = os.path.join(tmp, "PKGBUILD")

        self.enterContext(
            mock.patch.object(make_pkgbuild.subprocess, "check_call", fake_curl)
        )
        self.get_workspace_root = self.enterContext(
            mock.patch.object(updrustcrates, "get_workspace_root", return_value=DATA)
        )
        self.check_lockfile = self.enterContext(
            mock.patch.object(updrustcrates, "check_lockfile")
        )

    def write(self, text):
        with open(self.pkgbuild, "w", encoding="utf-8") as fp:
            fp.write(text)

    def read(self):
        with open(self.pkgbuild, encoding="utf-8") as fp:
            return fp.read()

    def update(self):
        updrustcrates.update_rust_crates(self.pkgbuild, TARGET, verbose=False)

    def run_main(self, *args):
        """Run main() with `args`, return its exit code and stderr"""
        stderr = io.StringIO()
        with (
            mock.patch.object(sys, "argv", ["holo-updrustcrates", *args]),
            contextlib.redirect_stderr(stderr),
        ):
            try:
                updrustcrates.main()
            except SystemExit as e:
                return e.code, stderr.getvalue()
        return 0, stderr.getvalue()

    def test_refresh(self):
        # Only the section changes, not the maintainer's edits around it
        head = self.head.replace("pkgrel=1", "pkgrel=3")
        tail = "\n# Maintainer's notes\n"
        self.write(head + OLD + tail)
        self.update()
        expected = self.expected.replace("pkgrel=1", "pkgrel=3") + tail
        self.assertEqual(self.read(), expected)
        self.get_workspace_root.assert_called_once_with(TARGET)
        self.check_lockfile.assert_called_once_with(TARGET)

    def test_empty_section(self):
        # Filling an empty section gives the same PKGBUILD as holo-make-rust-pkgbuild
        self.write(self.head + EMPTY)
        self.update()
        self.assertEqual(self.read(), self.expected)

    def test_no_change(self):
        # An up to date PKGBUILD is not rewritten
        self.write(self.expected)
        os.utime(self.pkgbuild, ns=(0, 0))
        self.update()
        self.assertEqual(os.stat(self.pkgbuild).st_mtime_ns, 0)

    def test_main(self):
        self.write(self.head + EMPTY)
        self.assertEqual(self.run_main("-q", "-p", self.pkgbuild, TARGET), (0, ""))
        self.assertEqual(self.read(), self.expected)

    def test_main_errors(self):
        # A missing or broken PKGBUILD fails before running cargo
        cases = {
            "missing PKGBUILD": None,  # first, before any file is written
            "no markers": self.head,
            "malformed markers": OLD + OLD,
        }
        for name, text in cases.items():
            with self.subTest(name):
                if text is not None:
                    self.write(text)
                code, stderr = self.run_main("-q", "-p", self.pkgbuild, TARGET)
                self.assertEqual(code, 1)
                self.assertTrue(stderr.startswith("holo-updrustcrates: "), stderr)
                self.get_workspace_root.assert_not_called()
                self.check_lockfile.assert_not_called()

    def test_main_lock_mismatch(self):
        self.check_lockfile.side_effect = subprocess.CalledProcessError(101, "cargo")
        self.write(self.head + OLD)
        code, stderr = self.run_main("-q", "-p", self.pkgbuild, TARGET)
        self.assertEqual(code, 1)
        self.assertTrue(stderr.startswith("holo-updrustcrates: "), stderr)
        self.assertEqual(self.read(), self.head + OLD)

    def test_main_unhandled_source(self):
        self.write(self.head + EMPTY)
        error = make_pkgbuild.UnhandledSource("Unhandled registry")
        with mock.patch.object(updrustcrates, "get_rust_crates", side_effect=error):
            code, stderr = self.run_main("-q", "-p", self.pkgbuild, TARGET)
        self.assertEqual(
            (code, stderr), (1, "holo-updrustcrates: Unhandled registry\n")
        )
        self.assertEqual(self.read(), self.head + EMPTY)


if __name__ == "__main__":
    unittest.main()
