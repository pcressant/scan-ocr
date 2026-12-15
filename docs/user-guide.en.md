# ScanOCR User Guide

ScanOCR scans paper pages with a flatbed scanner, recognizes their text, and lets
you read, correct, export, and print the result. It is designed to be fully usable
with the keyboard and with the Orca screen reader, and it also works without Orca.

This guide describes the application as it currently behaves. A French version is
available in [user-guide.fr.md](user-guide.fr.md).

## Contents

1. Starting ScanOCR
2. The window
3. Moving around with the keyboard
4. Scanning a page or importing a PDF
5. Reading and correcting the text
6. Managing pages
7. The page image and its context menu
8. Exporting, saving, and printing
9. Preferences
10. Closing ScanOCR
11. Keyboard shortcuts
12. Troubleshooting

## 1. Starting ScanOCR

ScanOCR needs these components on the computer:

- SANE, which provides the `scanimage` command;
- Tesseract with English language data, plus the data of any other language you
  want to recognize;
- `unpaper`, which cleans up scanned images before recognition.

If one of them is missing, ScanOCR does not open its normal window. It shows a
message listing every missing component at once, with a Quit button. Printing is
optional: ScanOCR works without a printer.

From the project directory, start ScanOCR with:

```sh
nix run .
```

### Optional Orca extension

With the optional ScanOCR extension for Orca, Orca automatically starts reading
each newly scanned page. How to install and approve it depends on how ScanOCR
was installed:

- **With the Arch Linux or Nix package**, the extension is already on the
  system. Run:

  ```sh
  scanocr-install-orca-extension
  orca --replace
  ```

- **Otherwise**, download `scanocr-orca-extension-X.Y.Z.tar.gz`, where `X.Y.Z`
  is your ScanOCR version, from the
  [releases page](https://github.com/pcressant/scan-ocr/releases), then run:

  ```sh
  tar xf scanocr-orca-extension-X.Y.Z.tar.gz
  cd scanocr-orca-extension-X.Y.Z
  ./scripts/install-orca-extension.sh
  orca --replace
  ```

- **From a copy of the source code**, run `./scripts/install-orca-extension.sh`
  then `orca --replace` from its top directory.

Reinstall and approve the extension again after every ScanOCR update that changes
it. Without the extension, everything else works; you simply start reading
yourself.

## 2. The window

The window contains, in order:

- a header bar with the **Scan** button at the start and the **Main Menu** button at
  the end;
- the **Pages** list, with one entry per scanned page;
- the **OCR text** area, an editable text containing all pages one after another;
- the image preview of the selected page, to the right of the text. It is meant for
  sighted people and is never a keyboard stop.

When no page has been scanned yet, the list says "No scanned pages" and the text
area is unavailable.

## 3. Moving around with the keyboard

- **Tab** and **Shift+Tab** move between the Scan button, the Main Menu button, the
  page list, and the text.
- **F6** switches directly between the page list and the text. Coming back to the
  text returns the caret to where you were in the selected page.
- In the page list, **Up** and **Down** choose a page, and **Enter** moves to its
  text.
- **F10** opens the Main Menu from anywhere in the window. You can also reach the
  Main Menu button with Tab and press **Enter** or **Space**.
- **Ctrl+?** opens the list of keyboard shortcuts.
- **F1**, or **User Manual** in the Main Menu, opens this guide in your web
  browser, in French when the interface is French and in English otherwise.

### What the "selected page" is

One page is always the selected page as soon as the document contains pages. It is
the page you were last working on:

- choosing a page in the list selects it;
- moving the caret in the text into another page selects that page;
- a new scan selects the new page.

Moving focus elsewhere does not change the selection. Actions such as Remove
Selected Page, Save Page as PNG, and Print Page use the selected page.

## 4. Scanning a page or importing a PDF

1. Put the sheet on the scanner glass.
2. Press **Alt+S**, or activate the **Scan** button.
3. ScanOCR announces "Scanning… Press Escape to cancel." While scanning, the Scan
   button becomes **Cancel Scan**.
4. When recognition is finished, the new page is added at the end of the document,
   the caret is placed at its start, and, with the Orca extension, Orca reads the
   new page.

Scanning and recognition can take up to about a minute depending on the resolution.

### Cancelling a scan

Press **Escape**, or activate **Cancel Scan**. The scanner stops, no page is added,
and ScanOCR announces "Scan cancelled". If a dialog or a menu is open, Escape closes
it first.

### Choosing the scanner

ScanOCR uses the preferred scanner set in Preferences when it is connected.
Otherwise, if exactly one scanner is connected, ScanOCR uses it. If several
scanners are connected and none of them is the preferred scanner, ScanOCR asks
which one to use for this session; your preference is not changed.

### Orientation

If a sheet is placed sideways or upside down, ScanOCR normally detects it and
recognizes the text in the right direction. You can turn this off in Preferences
with **Automatic Orientation**. The detected orientation of each page is spoken as
the description of its list entry, for example "Orientation: 180 degrees".

### Importing a PDF

ScanOCR can recognize the text of a PDF made of page images, such as a document
scanned elsewhere.

1. Press **Ctrl+O**, or choose **Import PDF…** in the Main Menu.
2. Choose the PDF file in the standard open dialog.
3. ScanOCR announces "Importing … Press Escape to cancel." and then "Page 1 of 5
   recognized", "Page 2 of 5 recognized", and so on. The Scan button becomes
   **Cancel Import**.
4. When every page is recognized, all pages are added at the end of the document at
   once, the caret is placed at the start of the first imported page, and, with the
   Orca extension, Orca reads from there.

Each PDF page is converted to a gray image at 300 dots per inch, then goes through
the same orientation detection, preprocessing, and recognition as a scanned page.
The OCR language and the other OCR preferences apply; the scanner resolution and
mode do not. The PDF file itself is never modified.

### Checking the orientation of an imported PDF

With **Automatic Orientation** on, each PDF page placed sideways or upside down is
detected and turned upright, exactly like a scanned page. To let you check the PDF,
the title line of the first imported page ends with an import report, which Orca
reads first, for example:

- "Page 3. Import of letter.pdf: PDF pages turned upright: 2 (180 degrees), 5 (90
  degrees)". The numbers are page numbers in the PDF and the correction applied;
- "Import of letter.pdf: no page needed turning";
- "Import of letter.pdf: automatic orientation is off".

The report is part of the protected title, so it is not exported with the text. It
disappears at the next scan or import. To keep a corrected copy of the PDF, use
**Export Images as PDF…**; to change a page's orientation yourself, use its
Rotation menu or Alt+Left and Alt+Right.

Press **Escape** or activate **Cancel Import** to stop: no page of that PDF is added.
If a page cannot be read, ScanOCR reports the error and adds no page of that PDF.

You can also import from a terminal:

```sh
nix run . -- document.pdf
```

Several PDF files can be given at once; they are imported one after another. If
ScanOCR is already open, the PDF is imported into the open window. A PDF chosen
while a scan or another import is running is imported afterwards.

PDF import needs the `pdfinfo` and `pdftoppm` commands from Poppler. Without them,
Import PDF is unavailable and everything else keeps working.

## 5. Reading and correcting the text

### One continuous document

All pages are shown one after another in the same text area.

- With a single page, the text contains only that page, without a title.
- With several pages, each page starts with a title line such as **Page 1**,
  **Page 2**. Orca reads these lines during continuous reading and when you move
  line by line. Page titles also follow the list order.

### Moving between pages in the text

- **Ctrl+Page Down** moves the caret to the title of the next page.
- **Ctrl+Page Up** moves the caret to the title of the previous page.
- A beep means there is no next or previous page.

### Correcting the text

The text is freely editable, and your corrections are kept for each page. Page
titles are protected: typing inside a title, pressing Backspace at the very
beginning of a page, or deleting a selection that crosses a title is refused with a
beep. To delete text across two pages, delete it separately in each page.

Your corrections are used when you export the text.

## 6. Managing pages

These actions are in the Main Menu. Most of them also have a shortcut.

- **Move Page Up** (**Alt+Up**) and **Move Page Down** (**Alt+Down**) change the order
  of the selected page. Page names and titles are renumbered.
- **Rotate Left** (**Alt+Left**) and **Rotate Right** (**Alt+Right**) turn the image of
  the selected page by 90 degrees. Rotation affects the image, its preview, its
  export, and its printing. It does not recognize the text again.
- **Remove Selected Page** removes the selected page. In the page list, the
  **Delete** key does the same. The next page becomes selected, or the new last page
  if you removed the last one.
- **Remove Last Page** removes the page at the end of the list, whatever page is
  selected. It is handy to discard a failed last scan.
- **Clear Document…** removes all pages after asking for confirmation.

Removing a page is immediate and cannot be undone. If you were working in the text,
focus stays in the text; if you were in the list, focus stays in the list.

## 7. The page image and its context menu

The preview beside the text shows the selected page's image with its current
orientation. The image menu contains:

- **Rotation**, a submenu with 0°, 90°, 180°, and 270°. The current orientation is
  checked;
- **Open**, which opens an upright copy of the image in the default image
  application. Changes made in that application are not brought back into ScanOCR;
- **Print…**, which prints the selected page;
- **Save…**, which saves the selected page as a PNG image.

To open this menu:

- with the keyboard, move to a page in the list and press the **Menu** key or
  **Shift+F10**;
- with a mouse, right-click the image.

When the menu closes, focus returns to the page in the list.

## 8. Exporting, saving, and printing

All these actions open the standard GNOME save or print dialog. Cancelling a dialog
changes nothing and returns focus to where you were. A short message confirms each
successful export.

- **Export Text…** (**Ctrl+S**) saves the corrected text of all pages to one UTF-8
  text file. Page titles are not included; pages are separated by a page break
  character (form feed).
- **Save Page as PNG…** (**Ctrl+Shift+S**) saves the selected page's image, upright.
- **Export Images as PDF…** (**Ctrl+Shift+E**) saves all page images to one PDF file,
  one image per PDF page, at their real paper size. An identity card stays the size
  of an identity card.
- **Print Page…** (**Ctrl+P**) prints the selected page's image.
- **Print Document…** (**Ctrl+Shift+P**) prints the images of all pages.

Printed images keep their real size and orientation. An image is reduced only if it
is larger than the paper.

Images are always made from the original scan, with the page's current rotation
and the background whitening you chose. The original is never modified.

### Background whitening

A page scanned in **Gray** or **Color** keeps the slight gray of the paper. For a
photocopy this wastes toner and looks dull. **Background Whitening** in the
Preferences, under **Images**, raises that gray to white:

- **Off**, the default, keeps the scan exactly as it came from the scanner.
- **Light** whitens a paper that is only slightly gray.
- **Strong** whitens a darker paper. Very pale text may fade, so use **Light**
  first and only move to **Strong** if the background is still gray.

The setting applies to the preview, to a page saved as PNG, to an exported PDF,
and to printing. It never changes the scanned file, so you can switch back at any
time, and it never affects the recognized text: OCR works on its own copies.

### Default printer

If you choose a default printer in Preferences, it is already selected when the
print dialog opens. If that printer is no longer available, ScanOCR tells you so
first: **Continue** opens the print dialog so you can choose another printer, and
**Cancel** returns to your work. Your preference is kept.

## 9. Preferences

Open **Preferences** from the Main Menu. Changes are saved immediately.

### Scanner

- **Scanner**: the preferred scanner, or "No preferred scanner". A scanner that is
  not currently connected is shown as "Unavailable scanner". If the scanner options
  cannot be read, the reason is given below the scanner name.
- **Resolution**: the scan resolution offered by the scanner, in dots per inch. A
  higher resolution is more precise but slower.
- **Mode**: Color, Gray, or Black and White, as offered by the scanner.

### OCR

- **OCR Language**: the language used to recognize text. English is always
  available; other languages depend on the installed Tesseract data.
- **Preprocessing**: cleans the image before recognition. Leave it on unless it harms
  a particular document.
- **Automatic Orientation**: detects sideways or upside-down sheets.

### Images

- **Background Whitening**: Off, Light, or Strong. It raises the gray of the paper
  to white in the preview, in a saved PNG, in an exported PDF, and when printing.
  The scanned file is never changed and the recognized text is unaffected.

### Printing

- **Default Printer**: "System Default" or one of your printers. The list is filled
  in while printers are found. A saved printer that is no longer found is shown as
  "Unavailable printer".

### Interface

- **Interface Language**: System Default, English, or another installed
  translation. It applies after restarting ScanOCR and is independent from the OCR
  language.

## 10. Closing ScanOCR

ScanOCR does not save the document automatically. Before closing, export the text
or the images you want to keep.

**Ctrl+Q**, **Quit** in the Main Menu, or closing the window closes ScanOCR at once,
without asking for confirmation.

When ScanOCR closes, the scanned images and temporary copies are deleted.

ScanOCR remembers its window size and whether the window was maximized. Closing
ScanOCR while the window is maximized reopens it maximized; otherwise it reopens
at the size it had.

## 11. Keyboard shortcuts

### General

- **Alt+S**: scan a page
- **Ctrl+O**: import a PDF
- **Escape**: cancel a running scan or import
- **F10**: open the Main Menu
- **F1**: open the user manual
- **Ctrl+?**: show keyboard shortcuts
- **Ctrl+Q**: quit

### Navigation

- **Tab** and **Shift+Tab**: move between the main areas
- **F6**: switch between the page list and the text
- **Enter** in the page list: go to the page's text
- **Ctrl+Page Down**: next page in the text
- **Ctrl+Page Up**: previous page in the text
- **Menu** or **Shift+F10** on a page in the list: open the image menu

### Pages

- **Alt+Up** and **Alt+Down**: move the selected page
- **Alt+Left** and **Alt+Right**: rotate the selected page
- **Delete** in the page list: remove the selected page

### Export and printing

- **Ctrl+S**: export text
- **Ctrl+Shift+S**: save the selected page as PNG
- **Ctrl+Shift+E**: export images as PDF
- **Ctrl+P**: print the selected page
- **Ctrl+Shift+P**: print the document

## 12. Troubleshooting

- **"ScanOCR Cannot Start"**: install the listed components and start ScanOCR again.
- **"No scanner was found by SANE"**: check that the scanner is switched on and
  connected, then scan again. `scanimage -L` in a terminal lists the scanners SANE
  can see.
- **The scan fails**: the message names the step that failed (acquisition, image
  orientation, preprocessing, or OCR) and its reason. Try again; if preprocessing
  fails repeatedly, turn Preprocessing off.
- **The text is poor or in the wrong language**: check the OCR Language, try a higher
  resolution, and make sure the sheet lies flat.
- **Orca does not start reading a new page**: check that the ScanOCR extension is
  installed, approved, and enabled, reinstall it after an update, and restart Orca
  with `orca --replace`. ScanOCR itself keeps working; you can start reading
  yourself.
- **Import PDF is unavailable or the import fails**: install Poppler (`pdfinfo` and
  `pdftoppm`). A password-protected or damaged PDF cannot be imported.
- **The default printer is unavailable**: switch the printer on, or choose another
  printer in the print dialog or in Preferences.
