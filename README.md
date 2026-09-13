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
nix-shell \
  -p 'python3.withPackages (ps: [ ps.pygobject3 ])' gtk4 libadwaita \
  --run 'python3 -m scanocr'
```

This development command does not modify the NixOS, Home Manager, or flake
configuration.

Run the model tests independently of GTK:

```sh
python3 -m unittest -v
```

## Orca extension

The optional package extension is in `orca-extension/scanocr/`. Install and
approve it for the current user with:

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
are English. `po/POTFILES.in` covers the application; the package extension has
its own extraction files under `orca-extension/scanocr/po/` because Orca loads
extension catalogs from inside that package.

