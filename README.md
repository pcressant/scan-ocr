# ScanOCR

[![CI](https://github.com/pcressant/scan-ocr/actions/workflows/ci.yml/badge.svg)](https://github.com/pcressant/scan-ocr/actions/workflows/ci.yml)
[![License: GPL v3+](https://img.shields.io/badge/license-GPL--3.0--or--later-blue.svg)](LICENSE)

**Scan a page, then read it with your screen reader.** ScanOCR is a small
GNOME application, designed first for blind and visually impaired people,
that acquires a page from a flatbed scanner, turns it upright, recognizes its
text, and places that text in an editable document. With the optional Orca
extension, every new page is read aloud as soon as it is ready.

![The ScanOCR window: a list of pages, the recognized text, and the page image](docs/screenshots/main-window.png)

- Entirely usable with the keyboard, through standard GTK4/libadwaita widgets
  exposed to assistive technologies; Orca is optional, never required.
- Automatic page orientation, optional image cleanup, and OCR in every
  language Tesseract has data for.
- All pages in one continuous text with `Page N` headings, easy to review,
  correct, and read in one go.
- Import of image PDFs; export to text, PNG, and PDF; printing.
- English and French interface and user guides.

More screenshots: [page menu](docs/screenshots/page-menu.png),
[preferences](docs/screenshots/preferences.png), and the French interface
([window](docs/screenshots/main-window.fr.png),
[preferences](docs/screenshots/preferences.fr.png)).

## Quick start

| Distribution | Command |
| --- | --- |
| Arch Linux | `cd packaging/arch && makepkg -si` ([details](#install-on-arch-linux)) |
| Nix / NixOS | `nix run github:pcressant/scan-ocr` ([details](#run-in-the-local-nix-environment)) |

Start **ScanOCR**, press **Alt+S** to scan, and the text appears in the editor
with the caret at the start of the new page. **F1** opens the user guide.

## How it works

ScanOCR is a small accessible GNOME application which acquires one flatbed page
through SANE, detects its orientation, preprocesses it, and recognizes its text.
It deliberately does not implement ADF or duplex yet. Image PDFs can be imported
from the Main Menu (Ctrl+O) or with `scanocr document.pdf`; each page is rendered
in gray at 300 dpi by Poppler (`pdfinfo`, `pdftoppm`, optional) and recognized like
a scan.

User guides: [English](docs/user-guide.en.md) and [français](docs/user-guide.fr.md).
The Nix package converts them to HTML with pandoc; **User Manual** (F1) opens the
guide matching the interface language in the default browser. Packaging exposes
the HTML directory through `SCANOCR_DOC_DIR`; a source checkout falls back to the
Markdown guides, and an installed copy to `<prefix>/share/doc/scanocr`.

The corrected text of all pages can be exported to one UTF-8 text file, with a
form feed between pages. The selected page image can be saved as PNG, all page
images can be exported to one PDF, and the selected page or the whole document
can be printed. Images are always produced from the untouched original, with the
page's current `orientation` and the configured background whitening, so a manual
rotation is visible in the preview beside the text and in every exported or
printed image; the original file itself is never modified. PDF pages and printed
images keep their scanned physical size; printing only shrinks an image larger
than the paper. Rotating a page does not run OCR again.

A gray or colour scan keeps the paper tint the scanner captured. **Background
Whitening** in Preferences raises that tint to white when a page is shown, saved,
exported, or printed, which is what a photocopy usually wants. It is off by
default and offers **Light** and **Strong**; it changes nothing on disk, so
turning it off restores the previous output exactly, and OCR is unaffected
because recognition works on its own copies.

The text view shows all pages as one continuous, editable document. With
several pages, each page starts with a non-editable `Page N` heading line that
Orca reads during Say All and line navigation; a single page has no heading, and
list rows are named `Page N`, or `Page` for a single page. A new scan is appended
at the end, the caret is placed on its heading, and the optional Orca extension
starts native Say All from there. Moving the caret selects the matching page in
the list, and choosing a page in the list moves the caret to its remembered
position. Ctrl+Page Down and Ctrl+Page Up move the caret to the next or previous
page heading. Removing a page while working in the text keeps focus in the text.

A running scan is announced and can be cancelled with Escape or the Scan button,
which becomes Cancel Scan while scanning. ScanOCR closes without asking for
confirmation and does not save pages automatically; scanned originals and
temporary copies are deleted when ScanOCR closes. The window size and maximized
state are remembered in GSettings and restored at the next launch.

A context menu on the page image offers Rotation (0°, 90°, 180°, or 270°, with
the current orientation checked), Open, Print, and Save. It opens with a
secondary click on the preview, or with the Menu key or Shift+F10 on a page in
the list, because the preview is never a keyboard focus stop. Open writes an
upright temporary PNG and passes it to the default image application; changes
made there are not imported back. Preferences can name a default printer, which
is preselected in the print dialog. When that printer is no longer available,
ScanOCR says so before opening the dialog, and the preference is kept.

The application preserves the phase-one accessibility design:

- a GTK- and Orca-independent `Document`/`Page` model;
- a GTK4/libadwaita list/detail interface;
- keyboard operation, focus, editable text, and caret restoration;
- AT-SPI exposure through standard GTK widgets;
- an optional Orca `main` user extension which starts native Say All.

## Runtime pipeline and dependencies

The normal Scan action discovers devices with `scanimage`, uses the configured
scanner when it is present, and otherwise uses the sole available scanner for
that session. If several scanners are available and the preferred scanner is
absent, ScanOCR asks which one to use. No hardware identifier is built in.

Each acquired PNM is retained unchanged for the lifetime of its `Page`. A
separate working copy is rotated according to Tesseract OSD, optionally passed
through `unpaper`, and finally recognized by Tesseract. Unreliable orientation
detection falls back to 0 degrees and processing continues. Manual rotation
changes the page's single `orientation` property directly.

Every launch checks all mandatory runtime capabilities before presenting the
normal window:

- `scanimage` from SANE;
- `tesseract` and its `eng` language data;
- `unpaper`.

All missing or unusable capabilities are reported together. The CUPS `lp`
client is optional and its absence does not prevent scanning or OCR. The old
`FakeScanner` remains a deterministic test/development fixture but is not used
by the normal Scan action.

Preferences are persisted with GSettings. Scanner resolution and mode choices
are derived from the selected device where SANE exposes them. OCR language,
preprocessing, automatic orientation, background whitening, and interface
language are independent.
The OCR language falls back only to mandatory `eng`; interface catalogs fall
back to complete English source strings.

ScanOCR does not contain NixOS-specific runtime code. External tools are
discovered through the execution environment/PATH. Distribution-specific
dependency wiring belongs to packaging.

## Run in the local Nix environment

From the repository root:

```sh
nix develop
python3 -m scanocr
```

Run the application directly from the flake, using either equivalent command:

```sh
nix run .
nix run .#scanocr
```

The application derivation lives in `package.nix`, independently of the flake.
It builds from plain nixpkgs, without flakes and without any overlay:

```sh
nix-build -E 'with import <nixpkgs> { }; callPackage ./package.nix { }'
```

The same file is what a NixOS or Home Manager configuration imports with
`pkgs.callPackage ./package.nix { }`.

This environment is local to the repository. It does not modify NixOS,
Home Manager, or any system flake configuration.

The development shell uses the project-local overlay in
`nix/orca-overlay.nix` and the Orca `main` revision pinned in `flake.lock`.
The overlay serves only the shell's Orca, so the flake remains self-contained
and does not depend on a local NixOS configuration checkout.

The flake provides SANE, `unpaper`, and Tesseract data for `eng`, `fra`, and
OSD. It also compiles and exposes the GSettings schema and gettext catalogs.

Run the model tests independently of GTK:

```sh
python3 -m unittest -v
```

## Install on Arch Linux

`packaging/arch/PKGBUILD` builds the `scanocr-git` package from the repository:

```sh
cd packaging/arch
makepkg -si
```

It builds a wheel from `pyproject.toml`, compiles the gettext catalogs, renders
the user guides to HTML, and installs the GSettings schema, the desktop entry,
the icons, the AppStream metadata, and the optional Orca extension. Its `check()` runs the whole test suite under
`xvfb-run`, so the interface tests run there too. Package names belong in the
PKGBUILD; application code checks capabilities, never distribution package
names.

Build a wheel without Arch, for any other installation route:

```sh
python3 -m build --wheel
```

## Orca extension

> **Upgrading from 0.2.0:** the application identifier changed to
> `io.github.pcressant.ScanOCR`, and the extension with it. Install and approve
> it again as below, then restart Orca; your ScanOCR preferences are kept.

The optional package extension is in `orca-extension/scanocr/`. Install and
approve it for the current user with:

```sh
./scripts/install-orca-extension.sh
orca --replace
```

The script looks for the extension beside itself, then under the `share`
directory of the same prefix, so the copy installed by a package works as
`scanocr-install-orca-extension`. Both the Arch package and `package.nix`
install the extension under `share/scanocr/orca-extension/scanocr` with that
helper.

Without the repository or such a package, each GitHub release also carries
`scanocr-orca-extension-X.Y.Z.tar.gz`, built by
`scripts/build-orca-extension-archive.py`. It keeps the repository layout, so
the same `./scripts/install-orca-extension.sh` runs from its top directory.

The script replaces the existing ScanOCR extension copy, removes Python cache
files, and runs Orca's approval command. The equivalent manual commands are:

```sh
install -d ~/.local/share/orca/extensions/scanocr
cp -a orca-extension/scanocr/. ~/.local/share/orca/extensions/scanocr/
orca --approve-extension scanocr
```

The command-line approval records the package hash. Restart Orca to load it:

```sh
orca --replace
```

Alternatively, after copying the directory, open Orca Preferences with
`orca --setup`, select **User Extensions**, and approve and enable ScanOCR
Integration there. This route can reload the extension in the current Orca
session. Any later modification to the extension changes its hash and requires
re-approval.

See [the manual test plan](docs/manual-test-plan.md) for the complete Orca and
Accerciser procedure, expected focus states, and all phase-one scenarios.

## Translation layout

Application strings use the stable gettext domain `scanocr`. Catalogs are
looked up in `SCANOCR_LOCALE_DIR`, then in `locale/` beside the package, then in
`<prefix>/share/locale`, so an installed copy finds them without any environment
variable. Source strings are English and a French catalog is included. `po/POTFILES.in` covers the
application; the package extension has its own extraction files under
`orca-extension/scanocr/po/` because Orca loads extension catalogs from inside
that package. Nix compiles the application catalog automatically.

The interface-language preference maps **System Default** to the process
locale, **English** to the source language, and lists only languages having an
installed `locale/<language>/LC_MESSAGES/scanocr.mo` catalog. Missing catalogs
fall back safely to English. This interface preference is independent from the
OCR-language preference.

## Screenshots

The pictures in `docs/screenshots/` are generated, not taken by hand. From
the development shell:

```sh
nix develop --command ./scripts/take-screenshots.sh
```

The script imports a generated two-page PDF through the real OCR pipeline on a
virtual display and captures the window in English and French. It needs no
scanner, printer, or Orca, and only a neutral stand-in scanner appears in the
preferences.

## Continuous integration and releases

Every push and pull request runs, on GitHub Actions: Ruff, Python compilation,
and validation of the gettext catalogs, GSettings schema, desktop entry, and
AppStream metadata; `nix flake check`, whose package build runs the whole test
suite under Xvfb, plus a build of `package.nix` without flakes; and a
`makepkg` build of the Arch package in an `archlinux` container.

To release, set `__version__` in `scanocr/__init__.py`, move the
**Unreleased** notes of [CHANGELOG.md](CHANGELOG.md) under the new version,
add a `<release>` to the AppStream metadata, commit, and push a matching
`vX.Y.Z` tag. The release workflow then publishes the GitHub release with the
source archive, the wheel, the Orca extension archive, and those notes. An existing tag can be published
from the **Release** workflow's *Run workflow* button.
