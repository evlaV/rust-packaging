"""
This module generates a placeholder PKGBUILD for a Rust crate we
wish to package for Arch. It probably makes most sense to use it
for crates that produce binaries, rather than libraries.
"""

import argparse
import hashlib
import os
import subprocess
import sys
import tempfile
import tomllib
import urllib.parse

SECTION_START = "## <rust_crates>"
SECTION_END = "## </rust_crates>"


class UnhandledSource(Exception):
    """A type of crate source we have not currently implemented
    support for."""


def get_workspace_root(package_directory):
    """Use cargo to find the workspace root, where Cargo.lock is"""
    output = subprocess.check_output(
        ["cargo", "locate-project", "--workspace", "--message-format", "plain"],
        cwd=package_directory,
        text=True,
    )
    return os.path.dirname(output.strip())


def check_lockfile(package_directory):
    """Use cargo to check that Cargo.lock matches Cargo.toml

    --locked makes cargo strictly adhere to the versions in Cargo.lock
    and fail instead of updating it, and --workspace keeps it from
    trying to update the dependencies. So this fails only if Cargo.lock
    is missing or no longer matches Cargo.toml.
    """
    subprocess.check_call(
        ["cargo", "update", "--workspace", "--locked", "--quiet"],
        cwd=package_directory,
    )


def get_locked_sources(lockfile):
    """Obtain the rust package sources out of a Cargo.lock

    This refers to the locations from which Rust packages should be
    obtained, not Rust source code itself. The result is a list of
    (tarfile, URL, sha256sum) entries. The sha256sum is the checksum
    Cargo.lock records for crates.io crates, or None when it has none
    (git sources), so that the source is downloaded to compute it.

    We currently support only two source types:
    - crates.io
    - git sources hosted on github.com
    """
    with open(lockfile, "rb") as fp:
        lock = tomllib.load(fp)

    entries = []
    redirects = set()
    for pkg in lock.get("package", []):
        name = pkg["name"]
        version = pkg["version"]
        source = pkg.get("source")

        if source is None:
            continue

        kind, url = source.split("+", maxsplit=2)

        if kind == "registry":
            if url == "https://github.com/rust-lang/crates.io-index":
                # crates.io
                entries.append(
                    (
                        f"{name}-{version}.tar.gz",
                        f"https://static.crates.io/crates/{name}/{version}/download",
                        pkg.get("checksum"),
                    )
                )
                redirects.add(("crates-io", ()))
            else:
                raise UnhandledSource(
                    f"Unhandled registry {url}; only crates.io is currently supported."
                )
        elif kind == "git":
            parts = urllib.parse.urlparse(url)
            if parts.netloc == "github.com" and parts.scheme == "https":
                entries.append(
                    (
                        f"{name}-{version}.tar.gz",
                        f"https://github.com{parts.path}/archive/{parts.fragment}.tar.gz",
                        None,
                    )
                )
                redirects.add(
                    (
                        "git+"
                        + urllib.parse.urlunparse(
                            (
                                parts.scheme,
                                parts.netloc,
                                parts.path,
                                None,
                                parts.query,
                                None,
                            )
                        ),
                        (
                            (
                                "git",
                                urllib.parse.urlunparse(
                                    (
                                        parts.scheme,
                                        parts.netloc,
                                        parts.path,
                                        None,
                                        None,
                                        None,
                                    )
                                ),
                            ),
                            ("rev", urllib.parse.parse_qs(parts.query)["rev"][0]),
                        ),
                    )
                )
            else:
                raise UnhandledSource(
                    f"Unhandled git repository {url}; only github is currently supported."
                )
        else:
            raise UnhandledSource(
                f"Unhandled source kind {kind}; only registry and git are supported."
            )

    mapped = {}
    for tarfile, url, sha in entries:
        mapped.setdefault(url, []).append((tarfile, sha))

    entries = []
    for url, tarfiles in mapped.items():
        tarfiles.sort()
        tarfile, sha = tarfiles[0]
        entries.append((tarfile, url, sha))

    redirects = list(redirects)
    redirects.sort()

    return entries, redirects


def make_github_source(package):
    """Automatically derive a tarfile for the crate being packaged.

    This only works for crates whose metada lists them as being hosted
    on github (we examine the crate `repository` field to determine
    this.
    """
    name = package["name"]
    version = package.get("version")
    url = package.get("repository")
    if not url or not version:
        return []
    parts = urllib.parse.urlparse(url)
    if parts.netloc == "github.com" and parts.scheme == "https":
        url += f"/archive/v{version}.tar.gz"
        return [(f"{name}-{version}.tar.gz", url, None)]
    return []


def generate_shas(sources, verbose=True):
    """Pull list of sources and SHA256 them.

    This is done to automatically populate the sha256sums array in the
    resulting PKGBUILD. Sources with a known sha256sum (crates.io crates,
    from Cargo.lock) are not downloaded. If verbose is set, there will be
    some progress output (since downloading and sha256 summing can be
    quite time consuming).
    """
    shas = []
    for tarfile, url, sha in sources:
        if sha is not None:
            shas.append(sha)
            continue
        if verbose:
            print(f"Downloading {tarfile} from {url}", file=sys.stderr)
            sys.stderr.flush()
        with tempfile.TemporaryDirectory() as td:
            subprocess.check_call(
                ["curl", "-s", "-S", "-f", "-L", "-o", os.path.join(td, tarfile), url]
            )
            h = hashlib.sha256()
            with open(os.path.join(td, tarfile), "rb") as fp:
                while True:
                    chunk = fp.read(16384)
                    if len(chunk) == 0:
                        break
                    h.update(chunk)
        shas.append(h.hexdigest())
    return shas


def parse_manifest(manifest):
    """Parse Cargo.toml"""
    with open(manifest, "rb") as fp:
        return tomllib.load(fp)


def print_shell_list(fp, var, values):
    """Pretty print a list in bash format

    This matches expectations for formatting in a PKGBUILD, when a
    long array (e.g. of sha256sums or sources) is to be printed.
    There is one element per line, indented to match.
    """
    if len(values) == 0:
        print(f"{var}=()", file=fp)
        return

    if len(values) == 1:
        print(f"{var}=('{values[0]}')", file=fp)
        return

    print(f"{var}=('{values[0]}'", file=fp)
    pad = " " * (len(var) + 2)
    for v in values[1:-1]:
        print(f"{pad}'{v}'", file=fp)
    print(f"{pad}'{values[-1]}')", file=fp)


def print_rust_crates(fp, crates, crate_shas, redirects):
    """Print the rust_crates section of a PKGBUILD

    It has the crate sources and sha256sums from Cargo.lock, and the
    `_rust_prepare` function that prepare() calls. It goes at the bottom
    of the PKGBUILD, so it can be replaced as a whole.

    The arguments are:
    - `crates`: The crate sources parsed from Cargo.lock
    - `crate_shas`: A matching array of sha256sums.
    - `redirects`: The source replacements needed during build to use
      vendored sources.
    """
    print(f"{SECTION_START} Autogenerated, use holo-updrustcrates to refresh", file=fp)
    print("# Don't run updpkgsums, it puts these sums in sha256sums=()", file=fp)
    print_shell_list(fp, "source+", [f"{tf}::{url}" for tf, url, _ in crates])
    print_shell_list(fp, "sha256sums+", crate_shas)
    print(
        """\

_rust_prepare() {
  cd "$srcdir"

  holo-vendor-rust-sources -o vendored -L "$pkgname-$pkgver/Cargo.lock" *.tar.gz

  cd "$pkgname-$pkgver"

  mkdir -pv .cargo

  cat << EOF > .cargo/config.toml
""",
        file=fp,
    )

    for name, keys in redirects:
        print(f'    [source."{name}"]', file=fp)
        for k, v in keys:
            print(f'    {k} = "{v}"', file=fp)
        print('    replace-with = "vendored-sources"', file=fp)
        print(file=fp)

    print("    [source.vendored-sources]", file=fp)
    print('    directory = "${srcdir}/vendored"', file=fp)
    print("EOF", file=fp)
    print("}", file=fp)
    print(SECTION_END, file=fp)


def print_pkgbuild(fp, pkg, sources, shas, crates, crate_shas, redirects):
    """Print a PKGBUILD to stdout

    This is not a complete PKGBUILD, because the `package()`
    function is a stub, however it does contain all the necessary
    sources and shasums.

    The arguments are:
    - `pkg`: The [package] table of the parsed Cargo.toml file
    - `sources`: The sources of the crate itself
    - `shas`: A matching array of sha256sums.
    - `crates`: The crate sources parsed from Cargo.lock
    - `crate_shas`: A matching array of sha256sums.
    - `redirects`: The source replacements needed during build to use
      vendored sources.
    """

    print("# This file was partially generated by holo-make-rust-pkgbuild.", file=fp)
    print("# To update the crates, run holo-updrustcrates. It replaces the", file=fp)
    print("# rust_crates section at the bottom of this file.", file=fp)
    print(file=fp)

    for author in pkg.get("authors", []):
        print(f"# Maintainer (upstream): {author}", file=fp)

    name = pkg["name"]
    version = pkg.get("version", "")
    desc = pkg.get("description")
    homepage = pkg.get("homepage")
    crate_license = pkg.get("license")
    print(f"pkgname={name}", file=fp)
    print(f"pkgver={version}", file=fp)
    print("pkgrel=1", file=fp)
    print(
        "arch=('i686' 'pentium4' 'x86_64' 'arm' 'armv7h' 'armv6h' 'aarch64')", file=fp
    )
    if desc:
        print(f"pkgdesc='{desc}'", file=fp)
    if homepage:
        print(f"url='{homepage}'", file=fp)

    print_shell_list(
        fp,
        "source",
        [f"{tf}::{url}" for tf, url, _ in sources],
    )

    print_shell_list(fp, "makedepends", ["cargo", "holo-rust-packaging-tools"])
    print_shell_list(fp, "license", [crate_license] if crate_license else [])

    print_shell_list(fp, "sha256sums", shas)

    print(
        """\

prepare() {
  _rust_prepare
}

build () {
  cd "$srcdir/$pkgname-$pkgver"

  if [[ $CARCH != x86_64 ]]; then
    export CARGO_PROFILE_RELEASE_LTO=off
  fi

  cargo build --offline --features "${_features:-}" --release --target-dir target
}

package() {
  cd "$srcdir/$pkgname-$pkgver"
}
""",
        file=fp,
    )

    print_rust_crates(fp, crates, crate_shas, redirects)


def get_rust_crates(workspace, verbose=True):
    """Read the crate sources from the Cargo.lock in `workspace`

    Returns the crate sources, their sha256sums and the source
    replacements, as `print_rust_crates()` takes them.
    """
    crates, redirects = get_locked_sources(os.path.join(workspace, "Cargo.lock"))
    return crates, generate_shas(crates, verbose), redirects


def process_crate(target, fp, verbose=True):
    """Analyse a crate and produce an initial PKGBUILD

    The crate must be checked out locally in `target`. We'll write the
    initial PKGBUILD to `fp`. Note that the PKGBUILD is incomplete,
    because it's not clear how to publish an arbitary crate (so the
    `package()` routine is empty).
    """
    try:
        manifest = parse_manifest(os.path.join(target, "Cargo.toml"))

        package = manifest.get("package")
        if package is None:
            # A workspace root has no [package]: take [workspace.package]
            # and name the package after its directory
            package = dict(manifest.get("workspace", {}).get("package", {}))
            package["name"] = os.path.basename(os.path.abspath(target))

        workspace = get_workspace_root(target)
        check_lockfile(target)

        # Take fields set with `<field>.workspace = true` from the workspace root
        root = parse_manifest(os.path.join(workspace, "Cargo.toml"))
        inherited = root.get("workspace", {}).get("package", {})
        for key, value in package.items():
            if value == {"workspace": True}:
                package[key] = inherited.get(key)

        sources = make_github_source(package)
        shas = generate_shas(sources, verbose)
        crates, crate_shas, redirects = get_rust_crates(workspace, verbose)

        print_pkgbuild(fp, package, sources, shas, crates, crate_shas, redirects)
    except UnhandledSource as e:
        print(f"Error processing {target}: {e}", file=sys.stderr)
        sys.exit(1)


def main():
    """Entry point for this module

    We intend this to be run as a script but the pythonic way to
    package scripts now seems to be to allow setuptools to generate a
    hook script that calls out to a module function, and keep all the
    real code in site-packages.
    """
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "-q",
        "--quiet",
        dest="verbose",
        action="store_false",
        help="Don't produce tracing output while calculating SHAs",
    )
    parser.add_argument("target", help="directory containing crate to process")
    args = parser.parse_args()

    process_crate(args.target, sys.stdout, args.verbose)


if __name__ == "__main__":
    main()
