"""
Output test for holo-make-rust-pkgbuild.

Runs the tool on data/crate and compares its output with
data/crate/expected.PKGBUILD. cargo and curl are faked, so it runs offline.

Run with UPDATE_EXPECTED=1 to regenerate expected.PKGBUILD after an
intended change to the output.
"""

import io
import os
import subprocess
import unittest
from unittest import mock

from holo_rust import make_pkgbuild

DATA = os.path.join(os.path.dirname(__file__), "data", "crate")


def fake_curl(cmd, **kwargs):
    """Fake curl: write the URL to the file instead of downloading it"""
    with open(cmd[cmd.index("-o") + 1], "w", encoding="utf-8") as fp:
        fp.write(f"fake download of {cmd[-1]}")


class MakePkgbuildOutputTest(unittest.TestCase):
    def check_output(self, target, expected, lock_error=None):
        """Run the tool on DATA/target and compare with DATA/expected"""
        out = io.StringIO()
        with (
            mock.patch.object(make_pkgbuild.subprocess, "check_call", fake_curl),
            mock.patch.object(make_pkgbuild, "get_workspace_root", return_value=DATA),
            mock.patch.object(make_pkgbuild, "check_lockfile", side_effect=lock_error),
        ):
            make_pkgbuild.process_crate(os.path.join(DATA, target), out, verbose=False)

        expected = os.path.join(DATA, expected)
        if os.environ.get("UPDATE_EXPECTED"):
            with open(expected, "w", encoding="utf-8") as fp:
                fp.write(out.getvalue())

        with open(expected, encoding="utf-8") as fp:
            self.maxDiff = None
            self.assertEqual(out.getvalue(), fp.read())

    def test_output(self):
        self.check_output("demo", "expected.PKGBUILD")

    def test_no_license(self):
        self.check_output("demo-nolicense", "expected-nolicense.PKGBUILD")

    def test_no_repository(self):
        self.check_output("demo-core", "expected-core.PKGBUILD")

    def test_workspace_root(self):
        self.check_output(".", "expected-root.PKGBUILD")

    def test_lock_mismatch(self):
        error = subprocess.CalledProcessError(101, "cargo")
        with self.assertRaises(subprocess.CalledProcessError):
            self.check_output("demo", "expected.PKGBUILD", lock_error=error)


if __name__ == "__main__":
    unittest.main()
