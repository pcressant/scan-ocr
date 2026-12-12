"""Drive ScanOCR on a virtual display and capture the documentation screenshots.

Run through ``scripts/take-screenshots.sh``, which provides the virtual display,
a private session bus, in-memory settings, and a neutral stand-in scanner. The
pages are rendered from a generated PDF and recognized by the real pipeline
(Poppler, unpaper, and Tesseract), exactly as an imported PDF would be.

Usage: python3 scripts/screenshots.py LANGUAGE OUTPUT_DIRECTORY
"""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import tempfile

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Gdk", "4.0")
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
import cairo
from gi.repository import Gdk, Gio, GLib, Pango, PangoCairo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from scanocr.app import ScanOCRApplication  # noqa: E402
from scanocr.settings import SCHEMA_ID  # noqa: E402

WIDTH, HEIGHT = 1200, 760
TIMEOUT_SECONDS = 90

DOCUMENTS = {
    "en": (
        "eng",
        "letter.pdf",
        (
            (
                "Community Library",
                "Dear members,\n\n"
                "The reading room will reopen on Monday, 4 May, after two weeks of work. "
                "The new shelves leave wider aisles, and every bay now carries a large "
                "printed label as well as a tactile marker.\n\n"
                "We have also added a quiet desk with a flatbed scanner. Any visitor may "
                "scan letters, forms, or book pages and listen to the recognized text "
                "with a screen reader, or take it home as a text file.\n\n"
                "Opening hours stay the same: Tuesday to Saturday, from 10 a.m. to 6 p.m. "
                "Volunteers will be present on Wednesday afternoons to help anyone who "
                "wishes to try the new equipment.\n\n"
                "With our best regards,\nThe library team",
            ),
            (
                "Workshop Programme",
                "Accessible documents\n\n"
                "Session 1. Scanning a page, checking its orientation, and correcting "
                "the recognized text with the keyboard.\n\n"
                "Session 2. Reading long documents with continuous reading, and moving "
                "from one page heading to the next.\n\n"
                "Session 3. Exporting text, saving page images, and printing a copy for "
                "someone who prefers paper.\n\n"
                "Each session lasts one hour and welcomes up to six people. Please "
                "register at the front desk or by telephone.",
            ),
        ),
    ),
    "fr": (
        "fra",
        "courrier.pdf",
        (
            (
                "Bibliothèque du quartier",
                "Chers adhérents,\n\n"
                "La salle de lecture rouvrira le lundi 4 mai, après deux semaines de "
                "travaux. Les nouveaux rayonnages laissent des allées plus larges, et "
                "chaque travée porte désormais une grande étiquette imprimée ainsi "
                "qu'un repère tactile.\n\n"
                "Nous avons aussi installé un poste calme équipé d'un scanner à plat. "
                "Chacun peut y numériser des courriers, des formulaires ou des pages de "
                "livre, puis écouter le texte reconnu avec un lecteur d'écran, ou "
                "l'emporter sous forme de fichier texte.\n\n"
                "Les horaires ne changent pas : la bibliothèque reste ouverte du mardi "
                "au samedi, de dix heures à dix-huit heures.\n\n"
                "Bien cordialement,\nL'équipe de la bibliothèque",
            ),
            (
                "Programme des ateliers",
                "Documents accessibles\n\n"
                "Séance 1. Numériser une page, vérifier son orientation et corriger le "
                "texte reconnu au clavier.\n\n"
                "Séance 2. Lire de longs documents en lecture continue et passer d'un "
                "titre de page au suivant.\n\n"
                "Séance 3. Exporter le texte, enregistrer les images des pages et "
                "imprimer une copie pour qui préfère le papier.\n\n"
                "Chaque séance dure une heure et accueille jusqu'à six personnes.",
            ),
        ),
    ),
}


def write_sample_pdf(path: Path, pages) -> None:
    """A4 pages of plain serif text, as a scanned letter would look."""

    width, height, margin = 595.0, 842.0, 72.0
    surface = cairo.PDFSurface(str(path), width, height)
    context = cairo.Context(surface)
    for title, body in pages:
        context.set_source_rgb(1, 1, 1)
        context.paint()
        context.set_source_rgb(0, 0, 0)
        layout = PangoCairo.create_layout(context)
        layout.set_width(int((width - 2 * margin) * Pango.SCALE))
        layout.set_wrap(Pango.WrapMode.WORD)
        layout.set_markup(
            f'<span font="Serif Bold 18">{GLib.markup_escape_text(title)}</span>\n\n'
            f'<span font="Serif 12">{GLib.markup_escape_text(body)}</span>',
            -1,
        )
        context.move_to(margin, margin)
        PangoCairo.show_layout(context, layout)
        context.show_page()
    surface.finish()


def capture(path: Path) -> None:
    """Grab the whole virtual screen, which the window fills exactly."""

    subprocess.run(
        ["import", "-display", os.environ["DISPLAY"], "-window", "root", str(path)],
        check=True,
    )
    print(f"wrote {path}", flush=True)


class Director:
    """Advance through the scenes once the application is idle."""

    def __init__(self, app: ScanOCRApplication, output: Path, suffix: str, pages: int) -> None:
        self.app = app
        self.output = output
        self.suffix = suffix
        self.pages = pages
        self.failed = False

    def name(self, stem: str) -> Path:
        return self.output / f"{stem}{self.suffix}.png"

    def later(self, milliseconds: int, step) -> None:
        GLib.timeout_add(milliseconds, lambda: step() and False)

    def wait_for_import(self) -> bool:
        window = self.app._main_window
        if (
            window is not None
            and not window._scan_in_progress
            and len(window.document.pages) >= self.pages
        ):
            # Leave time for the preview, which is rendered off the main loop.
            self.later(2500, self.main_window)
            return GLib.SOURCE_REMOVE
        return GLib.SOURCE_CONTINUE

    def main_window(self) -> None:
        capture(self.name("main-window"))
        window = self.app._main_window
        allocation = window.preview.get_allocation()
        rectangle = Gdk.Rectangle()
        rectangle.x, rectangle.y = allocation.width // 3, allocation.height // 4
        rectangle.width = rectangle.height = 1
        window._popup_image_menu(window.preview, rectangle, focus_row=False)
        self.later(1000, self.page_menu)

    def page_menu(self) -> None:
        capture(self.name("page-menu"))
        window = self.app._main_window
        if window._image_popover is not None:
            window._image_popover.popdown()
        self.app.activate_action("preferences", None)
        # Scanner and printer discovery fill the rows asynchronously.
        self.later(4000, self.preferences)

    def preferences(self) -> None:
        capture(self.name("preferences"))
        self.app.quit()

    def give_up(self) -> bool:
        print("screenshots timed out", file=sys.stderr, flush=True)
        capture(self.output / "timed-out.png")
        self.failed = True
        self.app.quit()
        return GLib.SOURCE_REMOVE


def main() -> int:
    language, output = sys.argv[1], Path(sys.argv[2])
    ocr_language, file_name, pages = DOCUMENTS[language]
    output.mkdir(parents=True, exist_ok=True)

    settings = Gio.Settings.new(SCHEMA_ID)
    settings.set_string("interface-language", language)
    settings.set_string("ocr-language", ocr_language)
    settings.set_int("window-width", WIDTH)
    settings.set_int("window-height", HEIGHT)
    settings.set_boolean("window-maximized", False)

    with tempfile.TemporaryDirectory(prefix="scanocr-screenshots-") as directory:
        pdf = Path(directory) / file_name
        write_sample_pdf(pdf, pages)
        app = ScanOCRApplication()
        director = Director(app, output, "" if language == "en" else f".{language}", len(pages))
        GLib.timeout_add(250, director.wait_for_import)
        GLib.timeout_add_seconds(TIMEOUT_SECONDS, director.give_up)
        status = app.run([sys.argv[0], str(pdf)])
    return 1 if director.failed else status


if __name__ == "__main__":
    sys.exit(main())
