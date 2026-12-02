"""
Output test for holo-make-rust-pkgbuild.

Runs the tool on data/crate/demo and compares its output with
data/crate/expected.PKGBUILD. cargo and curl are faked, so it runs offline.

Run with UPDATE_EXPECTED=1 to regenerate expected.PKGBUILD after an
intended change to the output.
"""

import io
import json
import os
import tomllib
import unittest
from unittest import mock

from holo_rust import make_pkgbuild

DATA = os.path.join(os.path.dirname(__file__), "data", "crate")


def fake_curl(cmd, **kwargs):
    """Fake curl: write the URL to the file instead of downloading it"""
    with open(cmd[cmd.index("-o") + 1], "w", encoding="utf-8") as fp:
        fp.write(f"fake download of {cmd[-1]}")


def fake_cargo_metadata(cmd, **kwargs):
    """Fake cargo metadata: return the packages in Cargo.lock"""
    with open(os.path.join(DATA, "Cargo.lock"), "rb") as fp:
        packages = tomllib.load(fp)["package"]
    metadata = [
        {"name": p["name"], "version": p["version"], "source": p.get("source")}
        for p in packages
    ]
    return json.dumps({"packages": metadata, "workspace_root": DATA}).encode()


class MakePkgbuildOutputTest(unittest.TestCase):
    def check_output(self, target, expected):
        """Run the tool on DATA/target and compare with DATA/expected"""
        out = io.StringIO()
        with (
            mock.patch.object(make_pkgbuild.subprocess, "check_call", fake_curl),
            mock.patch.object(
                make_pkgbuild.subprocess, "check_output", fake_cargo_metadata
            ),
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


if __name__ == "__main__":
    unittest.main()
