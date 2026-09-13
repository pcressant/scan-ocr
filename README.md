# ScanOCR

ScanOCR is a phase-one accessibility prototype for a small GNOME scanning and
OCR application. Scanning and OCR are deliberately represented by five varied
text fixtures. There is no SANE, Tesseract, unpaper, CUPS, PDF, printing, or
export integration.

The prototype validates:

- a GTK- and Orca-independent `Document`/`Page` model;
- a GTK4/libadwaita list/detail interface;
- keyboard operation, focus, editable text, and caret restoration;
- AT-SPI exposure through standard GTK widgets;
- an optional Orca `main` user extension which starts native Say All.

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

The classic non-flake development environment is also available:

```sh
nix-shell
python3 -m scanocr
```

These environments are local to the repository. They do not modify NixOS,
Home Manager, or any system flake configuration.

Both development shells import the existing Orca overlay from
`/path/to/nixos/overlays` (resolved by Nix to its real path) and use the
Orca `main` revision pinned in `flake.lock`. The overlay is read only; this
project never edits the NixOS repository.

Run the model tests independently of GTK:

```sh
python3 -m unittest -v
```

## Orca extension

The optional package extension is in `orca-extension/scanocr/`. Install and
approve it for the current user with:

```sh
./scripts/install-orca-extension.sh
orca --replace
```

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

Application strings use the stable gettext domain `scanocr`. Source strings
are English and a French catalog is included. `po/POTFILES.in` covers the
application; the package extension has its own extraction files under
`orca-extension/scanocr/po/` because Orca loads extension catalogs from inside
that package. Nix compiles the application catalog automatically.

The future interface-language preference maps **System Default** to the process
locale, **English** to the source language, and lists only languages having an
installed `locale/<language>/LC_MESSAGES/scanocr.mo` catalog. Missing catalogs
fall back safely to English. This interface preference is independent from any
future OCR-language preference.
