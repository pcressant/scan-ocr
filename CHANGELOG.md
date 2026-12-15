# Changelog

All notable changes to ScanOCR are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/).

## [Unreleased]

### Changed

- The application identifier is now `io.github.pcressant.ScanOCR`. The desktop
  entry, the GSettings schema, and the PageReady D-Bus name, object path, and
  interface follow it. Saved preferences are kept, but the optional Orca
  extension changed and must be approved again with
  `scanocr-install-orca-extension` (or `./scripts/install-orca-extension.sh`),
  followed by `orca --replace`.

### Added

- An application icon, with a symbolic variant.
- AppStream metadata, so software centres can describe ScanOCR.
- Screenshots in English and French, regenerated with
  `scripts/take-screenshots.sh`.
- Continuous integration on GitHub: lint and metadata validation, the Nix
  package with its test suite, and the Arch Linux package.
- Release automation: pushing a `v*` tag publishes a GitHub release with the
  source archive, the wheel, and the notes from this file.
- The optional Orca extension can be installed without the repository: the
  Nix package now ships it with `scanocr-install-orca-extension`, like the
  Arch package, and each release carries a stand-alone
  `scanocr-orca-extension-X.Y.Z.tar.gz`. The user guides describe each route.

## [0.2.0] - 2026-10-22

### Added

- Real acquisition through SANE with dynamic scanner discovery, automatic
  orientation with Tesseract OSD, optional unpaper preprocessing, and
  Tesseract recognition, with a check of the required tools at launch.
- Preferences for the scanner, resolution, mode, OCR language, preprocessing,
  automatic orientation, and interface language.
- All pages shown as one continuous, editable text with `Page N` headings,
  and Ctrl+Page Down / Ctrl+Page Up to move between them.
- Import of image PDF documents from the menu (Ctrl+O) or the command line.
- Export of the text, of page images as PNG, and of all pages as one PDF;
  printing of a page or of the whole document, with a default printer.
- A page image context menu with rotation, Open, Print, and Save.
- Optional background whitening for gray and colour scans.
- Cancellation of a running scan or import with Escape.
- English and French user guides, opened with F1.
- Remembered window size and maximized state.
- Packaging for Nix (`package.nix`, buildable without flakes) and Arch Linux.

## Phase one - 2026-09-13

The accessible foundation, tagged `phase1-a11y-ui`: a GTK4/libadwaita
list/detail window operable from the keyboard with simulated pages, editable
text with caret restoration, a French interface, and the PageReady D-Bus
signal with the optional Orca extension that starts native Say All on each
new page.

[Unreleased]: https://github.com/pcressant/scan-ocr/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/pcressant/scan-ocr/releases/tag/v0.2.0
