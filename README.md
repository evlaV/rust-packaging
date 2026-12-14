# Holo Rust Packaging Tools

This repository contains Python tools to help with packaging Rust
applications in the approved way:
- `holo-make-rust-pkgbuild` generates a new PKGBUILD for a crate.
- `holo-updrustcrates` refreshes the crates in an existing PKGBUILD.
- `holo-vendor-rust-sources` vendors the crates when the package is
  built.

To generate a new PKGBUILD, invoke:

```bash
holo-make-rust-pkgbuild path/to/crate/source > PKGBUILD
```
 
This will yield a stub PKGBUILD in the current directory. You'll need to
complete it with any missing details, but it will contain:
- the package's own source and sha256sum, from the crate's repository
  URL.
- a `rust_crates` section at the bottom, with the crate sources, their
  sha256sums and a `_rust_prepare()` function that vendors them (using
  `holo-vendor-rust-sources`).
- some basic metadata from the crate:
   - name
   - version
   - license
   - description
   - makedepends
- a `prepare()` function that calls `_rust_prepare`.
- a minimal `build()` function, which you may need to extend.
- a no-op `package()` function that you will need to complete.

# Updating the crates

When the crates change, for example in a new upstream version, check
out the matching crate sources and run this next to the PKGBUILD:

```bash
holo-updrustcrates path/to/crate/source
```

It replaces the `rust_crates` section, from `## <rust_crates>` to
`## </rust_crates>`, with one generated from `Cargo.lock`. The rest of
the PKGBUILD is left alone, so don't edit inside the section. Use `-p`
to update another PKGBUILD.

Don't run `updpkgsums` on such a PKGBUILD: it puts the crate sums into
the main `sha256sums`. To update the package's own sums, run `makepkg -g`
and copy them from its output, where they come first.

# Migrating an existing PKGBUILD

To use `holo-updrustcrates` on a PKGBUILD that has no `rust_crates`
section:
1. Remove the crates from `source=()` and `sha256sums=()`, keeping the
   package's own sources.
2. Replace the vendoring code in `prepare()` with a call to
   `_rust_prepare`.
3. Add an empty section after `source=()` and `sha256sums=()`, usually
   at the end, since it appends to them:
   ```bash
   ## <rust_crates>
   ## </rust_crates>
   ```
4. Run `holo-updrustcrates` as above.

# License

MIT
