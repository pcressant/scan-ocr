# Manual GTK, AT-SPI, and Orca test plan

Passing unit tests is not sufficient to validate this phase. Perform these
tests in a graphical GNOME session using the target Orca `main` build.

## 1. Preparation

Confirm the local version:

```sh
orca --version
```

Install and approve the extension from the repository root:

```sh
install -d ~/.local/share/orca/extensions/scanocr
cp -a orca-extension/scanocr/. ~/.local/share/orca/extensions/scanocr/
orca --approve-extension scanocr
orca --replace
```

The recommended interactive alternative is `orca --setup`, followed by the
**User Extensions** page, where the copied extension can be approved and
enabled. If the package is edited after approval, copy it again and re-approve
it because Orca validates its SHA-256 hash.

Start ScanOCR in a second terminal:

```sh
nix run .#scanocr
```

Expected initial state: an empty page list, an unavailable empty text view, and
Scan as the first logical action.

In a French GNOME session, verify that the interface and accessible names are
French, for example **Numériser**, **Aucune page numérisée**, **Paramètres**,
**Raccourcis clavier**, and **Quitter**. Starting with an unavailable locale
must instead show the complete English source interface without empty strings.

## 2. Optional D-Bus observation

Before starting ScanOCR, monitor its signal in another terminal:

```sh
gdbus monitor --session \
  --dest io.github.pcressant.ScanOCR \
  --object-path /io/github/pcressant/ScanOCR/PageEvents
```

After ScanOCR starts, the exported interface can be inspected with:

```sh
gdbus introspect --session \
  --dest io.github.pcressant.ScanOCR \
  --object-path /io/github/pcressant/ScanOCR/PageEvents
```

Each successful real scan must produce exactly one `PageReady('page-…')`
signal. ScanOCR must still work normally if Orca is stopped or the extension is
disabled.

## 3. Accerciser observation

Run:

```sh
accerciser
```

Select the `ScanOCR` application after creating two pages. Verify:

- the application name is `ScanOCR` and the window name is `ScanOCR`;
- the page container has the list role and the name `Pages`;
- rows have the list-item role;
- row names are `Page 1` and `Page 2` in the untranslated UI, and `Page` when
  only one page exists;
- the current row exposes the selected state;
- the row description reports its orientation;
- the editor has the text role and the name `OCR text`;
- after a scan, the editor exposes `FOCUSED` and the caret offset of the new
  page start (0 for the first page, the `Page N` heading otherwise).

Initial observation showed that GTK 4.22 exposed the visible row labels as
children but left each `GtkListBoxRow` name empty. ScanOCR therefore sets the
row's accessible label and orientation description explicitly. Selection
continues to use GTK's native selected state; the word “selected” is not baked
into the label, avoiding duplicate Orca output.

## 4. New page and Say All

1. In ScanOCR, press Alt+S.
2. Confirm that a new page is appended and selected.
3. Confirm that focus moves to the OCR text and the caret starts at the new page
   start: offset 0 for the first page, its `Page N` heading line otherwise.
4. Confirm that Orca automatically begins native Say All once, without first
   speaking a duplicate application-generated message.
5. During the second paragraph, press a normal text-navigation key such as
   Right Arrow.
6. Confirm that Say All stops, focus remains in the text view, and subsequent
   character, word, and line navigation starts from a coherent caret position.

Repeat Alt+S with several pages. Every successful acquisition must receive a
new ID and must preserve its own editable OCR text.

Reproduce the previously observed stale-caret case explicitly:

1. On Page 1, move the caret to the final line.
2. Press Alt+S to create Page 2.
3. Confirm that focus is in Page 2's text editor.
4. In Accerciser, confirm that its AT-SPI caret offset equals the `PageReady`
   offset, at the `Page 2` heading, when the signal is emitted.
5. Confirm that Orca starts Say All at the beginning of Page 2, not at its final
   line.

## 5. List and text navigation

1. From the text view, press F6.
2. Confirm that focus lands directly on the selected page row.
3. Use Up and Down to change pages.
4. Confirm that selection and displayed text change while focus stays in the
   list.
5. Press Enter and confirm that focus moves to the selected page's position in
   the continuous text.
6. Press F6 again and confirm direct return to the corresponding row.
7. Repeat the cycle several times and confirm there is no focus trap.
8. With zero pages and again with populated pages, press Tab through the
   interface and confirm that neither scroll container nor its internal
   scrollbars become separate focus stops. Verify that the list and text still
   scroll normally with their standard keyboard commands and with a pointing
   device.

## 6. Edited text and caret restoration

1. Select Page 2 and press Enter.
2. Make a distinctive correction in its OCR text.
3. Move the caret to the middle of a later paragraph and note the approximate
   word.
4. Press F6, select Page 3, and press Enter.
5. Return through F6 to Page 2 and press Enter.
6. Confirm that the correction is intact and the caret returns to the saved
   position.
7. Press Alt+S and confirm that a genuinely new page always starts at its own
   heading, independently of the caret remembered for older pages.

## 7. Reordering and rotation

1. Focus Page 3 in the list.
2. Press Alt+Up.
3. Confirm that it becomes Page 2, stays selected, and keeps keyboard focus.
4. Confirm that Orca presents or can query the new `Page 2` name and that the
   headings in the text follow the new order.
5. Press Alt+Left, then Alt+Right.
6. Confirm that the selected page remains focused and its accessible
   orientation description changes to 270 degrees and then 0 degrees.
7. At the first and last positions, confirm unavailable move actions are
   disabled and do not produce inconsistent selection.

## 8. Deletion and clearing

Test each case separately:

1. Focus an intermediate row and press Delete. Its successor must become
   selected and focused.
2. Focus the last row and press Delete. The new last row must become selected
   and focused.
3. Delete the only row. The document and editor must become empty and focus
   must move to Scan.
4. From the secondary menu, invoke **Remove Last Page**. With remaining pages,
   a valid selected row must receive focus; with no pages, Scan must receive it.
5. Invoke **Clear Document…**, choose Cancel, and confirm nothing changes.
6. Invoke it again, choose Clear, and confirm the list and editor are empty and
   focus is on Scan.

At no point should Orca retain focus on a removed `GtkListBoxRow`, announce an
impossible position, or leave text from a page that no longer exists.

## 9. Application menu

1. From the text, the list, and the Scan button, press F10 and confirm that the
   main menu opens each time and Escape returns focus to the previous widget.
   Press F1, then choose **User Manual** in the main menu: the default browser
   must open the French guide with a French interface and the English guide
   with an English interface.
   Open the main menu and choose **Preferences** (or **Paramètres** in French).
2. Confirm that Scanner, Resolution, Mode, OCR Language, Preprocessing,
   Automatic Orientation, and Interface Language are reachable and announced.
3. Confirm that scanner capabilities update without freezing keyboard access.
4. Confirm that interface and OCR languages remain independent.
5. Open **Keyboard Shortcuts** and verify the complete shortcut list.
6. Close the dialog, then use Ctrl+Q or **Quit** to close ScanOCR.

## 10. Failure-path check

Temporarily disable the ScanOCR extension from Orca Preferences and scan again.
The page must still be created, selected, editable, and keyboard accessible;
only automatic Say All should be absent. Re-enable the extension and confirm a
subsequent scan restores automatic Say All.

## 11. Physical scanner and orientation

Use the same text-heavy sheet with a SANE-supported flatbed scanner, placed in
turn at 0, 90, 180, and 270 degrees. For every position verify:

- SANE acquisition succeeds without a hardware-specific identifier in ScanOCR;
- `Page.orientation` reports the clockwise correction selected by OSD;
- recognized text is correctly oriented;
- the final focus is in the text view and the GTK/AT-SPI caret is 0;
- with the extension enabled, native Orca Say All starts once at the beginning.

Also scan a blank or otherwise orientation-ambiguous page. Processing must
continue with orientation 0. Disable Automatic Orientation and repeat one scan;
OSD must be skipped and manual rotations must still update the page. Disable
Preprocessing and verify OCR still runs on the correctly oriented working copy.

Finally, unplug the preferred scanner. With one other scanner, verify it can be
used for the session without changing the stored preference. With several,
verify ScanOCR asks for a session scanner. Confirm Preferences is fully usable
with keyboard navigation and Orca throughout.

## 12. Dependency and optional-capability messages

In controlled launch environments, hide each mandatory command and the English
Tesseract data in turn, then hide several together. The accessible startup
dialog must list every problem at once and expose Quit. Hiding only the CUPS
`lp` client must not prevent startup, scanning, OCR, editing, or saving.

## 13. Preview, export, and printing

1. Scan a text-heavy sheet placed upside down with Automatic Orientation
   disabled. Confirm that the image preview beside the text is upside down.
2. Press Alt+Right twice. Confirm that the preview turns immediately, the row
   description reports 180 degrees, and the preview alternative text reports
   the same page position and orientation.
3. Press Tab and F6 through the interface. Confirm that the preview and the new
   split handle never become focus stops and the page/text cycle is unchanged.
4. Press Ctrl+S. Confirm that the standard save dialog is announced with the
   `document.txt` name, cancel it, and confirm that no file is created and focus
   returns to its previous widget. Save again and open the file: every page's
   corrected text appears in list order with a form feed between pages.
5. Press Ctrl+Shift+S and save `page-N.png`. Confirm that the image opens
   upright, and that the success toast is announced by Orca.
6. Press Ctrl+Shift+E and save `document.pdf`. Confirm one PDF page per image,
   every page upright, and the scanned physical size. An identity card scanned at
   any resolution must measure about 85.6 × 54 mm in the PDF viewer at 100 %.
7. Press Ctrl+P, then Ctrl+Shift+P. Confirm that the print dialog is fully
   keyboard operable, that its preview and the printed sheets are upright, and
   that the identity card is printed at its real size.
8. Make the destination unwritable, or remove a scanned original from the
   temporary directory, and repeat an export. An accessible alert must describe
   the failure and any existing destination file must be preserved.
9. Without any configured printer or CUPS, confirm that scanning, OCR, editing,
   text/PNG/PDF export, and the print-to-file destination remain usable.
10. Scan the same page in Gray and in Color, then set **Background Whitening** to
    Light and to Strong in Preferences. Whether a page looks whiter cannot be
    asserted automatically. Confirm at each level that the preview updates as soon
    as the choice is made, without closing Preferences; that a saved PNG, an
    exported PDF, and a printed sheet show the same background; that the text
    stays legible, in particular any faint or pencil writing at Strong; that the
    recognized text is unchanged; and that returning to Off restores the previous
    appearance exactly. Confirm with Orca that the combo row announces its
    selection and that flat review on the image reads "background whitened" with
    the level. Repeat once with a Black and White scan, which must be unaffected.

## 14. Image context menu and default printer

1. With a page selected, secondary-click the image preview. Confirm that the
   menu offers Rotation, Open, Print…, and Save…
2. Open Rotation. Confirm four radio items, 0°, 90°, 180°, and 270°, with the
   current orientation checked and announced as checked by Orca. Choose 180°
   and confirm that the preview turns and the row description reports
   180 degrees. Press Alt+Right and confirm that the menu now checks 270°.
3. Focus a page row and press the Menu key, then Shift+F10. Confirm that the
   same menu opens each time, is fully keyboard operable, and that Escape or
   choosing an item returns focus to the selected row, including after a
   rotation.
4. Confirm that Tab and F6 still never stop on the preview.
5. Choose Open. Confirm that the default image application shows the page
   upright. Choose Print… and Save… and confirm they behave like Ctrl+P and
   Ctrl+Shift+S.
6. Open Preferences. Confirm that the Printing group lists System Default and
   the real printers (not Print to File) without freezing keyboard access.
   Choose a printer, close and reopen Preferences, and confirm it is still
   selected. Print and confirm it is preselected in the print dialog.
7. Turn that printer off or remove its queue. Reopen Preferences: the row must
   show "Unavailable printer: …" with an explanatory subtitle. Print: an
   accessible alert must report the unavailable printer; Continue opens the
   print dialog to choose another printer and Cancel returns focus. The stored
   preference must not change.
8. Choose System Default and confirm the print dialog opens directly.

## 15. Continuous multi-page text

1. Reinstall and re-approve the Orca extension (version 0.3), then restart Orca.
2. Scan one page. Confirm that the text has no page heading, the list row is
   named `Page`, and Say All reads the page from its beginning.
3. Scan a second page. Confirm that the first page text is still present, a
   `Page 1` heading now precedes it, the new text follows a `Page 2` heading,
   and Orca's Say All starts at `Page 2` and reads only the new page.
4. Press Up Arrow from the `Page 2` heading. Confirm that Orca reads the last
   line of page 1, and that line navigation back down reads `Page 2`.
5. Move the caret into page 1. Confirm that the list selection and preview
   follow page 1 without moving focus. Press F6, press Down Arrow in the list,
   and confirm that Orca says `Page 2`; press Enter and confirm the caret returns
   to its remembered position in page 2.
6. Try typing inside a heading, pressing Backspace at the start of a page, and
   deleting a selection that crosses a heading. Each must be refused with the
   error bell and leave the text unchanged. Typing at the start or end of a page
   text must edit that page.
7. Reorder, rotate, and remove pages. Headings must follow the list order; when
   only one page remains its heading disappears and its row is named `Page`.
8. Export the text and confirm it contains no headings and still separates pages
   with form feeds.

## 16. Scan cancellation, page navigation, and closing

1. Press Alt+S. Confirm that Orca announces "Scanning… Press Escape to cancel."
   and that the focused Scan button becomes Cancel Scan without losing focus.
2. Press Escape during acquisition. Confirm that scanimage stops, the scanner
   head returns, "Scan cancelled" is announced, no page is added, and the button
   is Scan again. Repeat during OCR, and with the Cancel Scan button.
3. With a dialog or menu open during a scan, confirm that Escape closes only the
   dialog or menu.
4. With three pages, press Ctrl+Page Down and Ctrl+Page Up in the text. Confirm
   that the caret moves to each `Page N` heading, Orca reads it, the list
   selection follows, and the first and last pages ring the bell.
5. In the text of page 2, use Remove Selected Page from the main menu. Confirm
   that focus stays in the text on the heading of the page that replaced it.
   Repeat from a list row and confirm that focus stays in the list.
6. Press Ctrl+Q with pages, and separately close the window with its close
   button. Confirm that ScanOCR closes immediately without a confirmation dialog.
7. After closing, confirm that the `scanocr-*` temporary directory is gone.
8. In Preferences, make scanner option reading fail (for example by unplugging
   the scanner after discovery and reselecting it). Confirm that the Scanner row
   subtitle reports the error.

## 17. PDF import

1. Press Ctrl+O, choose a multi-page image PDF, and confirm the start message and
   one "Page N of M recognized" message per page are announced without queueing
   long backlogs. The Scan button reads Cancel Import during the import.
2. When the import ends, confirm all pages are added at once after the existing
   pages, the caret is on the first imported page, and Orca Say All starts there.
3. Press Escape during an import; confirm "Import cancelled" and that no page of
   that PDF is added.
4. Import a password-protected or non-PDF file; confirm an accessible error names
   the PDF import step.
5. Run `nix run . -- first.pdf second.pdf` and confirm both are imported in order.
   With ScanOCR already open, run `nix run . -- third.pdf` and confirm it is
   imported into the open window.
6. Start a scan, choose Import PDF during it, and confirm the PDF is imported after
   the scan.
7. Hide `pdftoppm` from PATH; confirm Import PDF is unavailable and scanning still
   works.
8. Import a PDF whose pages are placed at 0, 90, 180, and 270 degrees with
   Automatic Orientation on. Confirm that Say All starts with the report naming
   the PDF pages turned upright and their correction, that the recognized text of
   every page is correct, and that exported text does not contain the report.
   Repeat with Automatic Orientation off and with an upright PDF.

## 18. Remembered window geometry

These checks need a real session; the automated tests cover the settings and the
window code, not the compositor.

1. Start ScanOCR, resize the window, and quit with Ctrl+Q. Restart and confirm the
   window reopens at the new size.
2. Maximize the window and quit with the window-manager close button. Restart and
   confirm the window reopens maximized.
3. Maximize, then unmaximize, then quit. Restart and confirm the window reopens at
   the size it had before it was maximized, not at the maximized size.
4. Repeat steps 1 to 3 under both X11 and Wayland: the maximized state is reported
   on different paths and only Wayland reports it asynchronously.
5. Confirm with `gsettings list-recursively io.github.pcressant.ScanOCR | grep window`
   that `window-width`, `window-height`, and `window-maximized` hold the expected
   values immediately after ScanOCR quits.
6. Check that restoring a maximized window does not disturb the validated new-page
   sequence: scan a page and confirm Orca Say All still starts at its heading.

## 19. Installed package

These checks need a real Arch Linux installation; the automated tests only
validate the metadata.

1. Run `makepkg -si` in `packaging/arch`. Confirm the build runs the test suite
   under `xvfb-run` and that it passes.
2. Run `scanocr` from a terminal and from the GNOME application grid. Confirm the
   launcher shows a name, a description, and a rendered icon.
3. Open Preferences. Confirm **Français** is offered as an interface language,
   select it, restart ScanOCR, and confirm the interface is in French.
4. Press F1 and confirm `/usr/share/doc/scanocr/user-guide.fr.html` opens in the
   browser while the interface is French, and the English guide otherwise.
5. Right-click a PDF in Files; confirm ScanOCR appears under *Open With* and that
   choosing it imports the PDF.
6. Under X11, confirm the running window matches the launcher icon instead of
   adding a second unmatched icon to the dash.
7. Run `scanocr-install-orca-extension`, then `orca --replace`, and confirm Say
   All still starts on a newly scanned page.
8. Remove the package and confirm `glib-compile-schemas` leaves no stale schema:
   `gsettings list-schemas | grep scanocr` prints nothing.
