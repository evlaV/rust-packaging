"""
This module refreshes the rust_crates section of a PKGBUILD from the
Cargo.lock of the crate it builds.
"""

import argparse
import io
import subprocess
import sys

from holo_rust.make_pkgbuild import (
    SECTION_END,
    SECTION_START,
    UnhandledSource,
    check_lockfile,
    get_rust_crates,
    get_workspace_root,
    print_rust_crates,
)


def split_rust_crates(text):
    """Split the text of a PKGBUILD around its rust_crates section

    Returns the text before the start marker line and the text after the
    end marker line. Raises ValueError if the markers don't form one
    section.
    """
    lines = text.splitlines(keepends=True)
    starts = [i for i, line in enumerate(lines) if line.startswith(SECTION_START)]
    ends = [i for i, line in enumerate(lines) if line.startswith(SECTION_END)]
    if not starts and not ends:
        raise ValueError(
            f"No {SECTION_START} section; add an empty marker pair "
            "where it should go (see README)"
        )
    if len(starts) != 1 or len(ends) != 1 or ends[0] < starts[0]:
        raise ValueError(f"Expected one {SECTION_START} ... {SECTION_END} section")

    return "".join(lines[: starts[0]]), "".join(lines[ends[0] + 1 :])


def update_rust_crates(pkgbuild, target, verbose=True):
    """Refresh the rust_crates section of `pkgbuild` from the crate in `target`"""
    with open(pkgbuild, encoding="utf-8") as fp:
        text = fp.read()
    # Check the markers before the slow part
    before, after = split_rust_crates(text)

    workspace = get_workspace_root(target)
    check_lockfile(target)

    section = io.StringIO()
    print_rust_crates(section, *get_rust_crates(workspace, verbose))
    new_text = before + section.getvalue() + after
    if new_text != text:
        with open(pkgbuild, "w", encoding="utf-8") as fp:
            fp.write(new_text)


def main():
    """Entry point for holo-updrustcrates"""
    parser = argparse.ArgumentParser(
        prog="holo-updrustcrates",
        description="Refresh the rust_crates section of a PKGBUILD",
    )
    parser.add_argument(
        "-q",
        "--quiet",
        dest="verbose",
        action="store_false",
        help="don't print the git sources being downloaded",
    )
    parser.add_argument(
        "-p",
        "--pkgbuild",
        default="PKGBUILD",
        help="PKGBUILD to update (default: PKGBUILD)",
    )
    parser.add_argument("target", help="directory containing the crate sources")
    args = parser.parse_args()

    try:
        update_rust_crates(args.pkgbuild, args.target, args.verbose)
    except (UnhandledSource, ValueError, OSError, subprocess.CalledProcessError) as e:
        print(f"holo-updrustcrates: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
