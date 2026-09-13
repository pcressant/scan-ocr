"""GTK4/libadwaita user interface for ScanOCR."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk

from . import APPLICATION_ID, APPLICATION_NAME
from .fake_scanner import FakeScanner
from .i18n import _
from .model import Document, Page


class ScanOCRWindow(Adw.ApplicationWindow):
    """The phase-one list/detail window."""

    def __init__(self, application: Adw.Application) -> None:
        super().__init__(application=application, title=APPLICATION_NAME)
        self.set_default_size(900, 620)

        self.document = Document()
        self.scanner = FakeScanner()
        self._updating_page_list = False

        self.page_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        self.page_list.add_css_class("navigation-sidebar")
        self.page_list.set_placeholder(Gtk.Label(label=_("No scanned pages")))
        self.page_list.connect("row-selected", self._on_row_selected)

        page_scroller = Gtk.ScrolledWindow(
            child=self.page_list,
            hscrollbar_policy=Gtk.PolicyType.NEVER,
            min_content_width=220,
        )

        self.text_view = Gtk.TextView(
            editable=True,
            left_margin=18,
            right_margin=18,
            top_margin=18,
            bottom_margin=18,
            wrap_mode=Gtk.WrapMode.WORD_CHAR,
        )
        self.text_view.update_property(
            [Gtk.AccessibleProperty.LABEL],
            [_('OCR text for the selected page')],
        )
        self.text_view.set_sensitive(False)
        text_scroller = Gtk.ScrolledWindow(child=self.text_view, hexpand=True, vexpand=True)

        split = Gtk.Paned(
            orientation=Gtk.Orientation.HORIZONTAL,
            start_child=page_scroller,
            end_child=text_scroller,
            position=250,
            shrink_start_child=False,
        )

        header = Adw.HeaderBar()
        scan_button = Gtk.Button(label=_("Scan"), action_name="win.fake-scan")
        scan_button.set_tooltip_text(_("Add a test page (Alt+S)"))
        header.pack_start(scan_button)

        menu = Gio.Menu()
        menu.append(_("Remove Last Page"), "win.remove-last")
        menu.append(_("Clear Document…"), "win.clear-document")
        menu_button = Gtk.MenuButton(
            icon_name="open-menu-symbolic",
            menu_model=menu,
            tooltip_text=_("Main Menu"),
        )
        header.pack_end(menu_button)

        toolbar_view = Adw.ToolbarView(content=split)
        toolbar_view.add_top_bar(header)
        self.set_content(toolbar_view)

        self._add_action("fake-scan", self._on_fake_scan)
        self._add_action("remove-last", lambda *_args: None)
        self._add_action("clear-document", lambda *_args: None)

    def _add_action(self, name: str, callback) -> None:
        action = Gio.SimpleAction.new(name, None)
        action.connect("activate", callback)
        self.add_action(action)

    def _on_fake_scan(self, _action: Gio.SimpleAction, _parameter: GLib.Variant | None) -> None:
        page = self.scanner.scan()
        self.document.add_page(page)
        self._rebuild_page_list()
        self._show_page(page)

    def _on_row_selected(self, _list_box: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
        if self._updating_page_list or row is None:
            return
        page = self.document.select(row.page_id)
        self._show_page(page)

    def _show_page(self, page: Page) -> None:
        self.text_view.set_sensitive(True)
        self.text_view.get_buffer().set_text(page.text)

    def _rebuild_page_list(self) -> None:
        self._updating_page_list = True
        while row := self.page_list.get_first_child():
            self.page_list.remove(row)

        selected_row = None
        total = len(self.document.pages)
        for index, page in enumerate(self.document.pages, start=1):
            row = Gtk.ListBoxRow(selectable=True, activatable=True)
            row.page_id = page.id

            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            box.set_margin_top(9)
            box.set_margin_bottom(9)
            box.set_margin_start(12)
            box.set_margin_end(12)
            box.append(Gtk.Image.new_from_icon_name("image-x-generic-symbolic"))

            labels = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            title = Gtk.Label(
                label=_("Page {position} of {total}").format(position=index, total=total),
                xalign=0,
            )
            orientation = Gtk.Label(
                label=_("Orientation: {degrees} degrees").format(degrees=page.orientation),
                xalign=0,
            )
            orientation.add_css_class("dim-label")
            labels.append(title)
            labels.append(orientation)
            box.append(labels)
            row.set_child(box)
            self.page_list.append(row)
            if page.id == self.document.selected_page_id:
                selected_row = row

        self.page_list.select_row(selected_row)
        self._updating_page_list = False


class ScanOCRApplication(Adw.Application):
    def __init__(self) -> None:
        super().__init__(application_id=APPLICATION_ID)

    def do_startup(self) -> None:
        Adw.Application.do_startup(self)
        GLib.set_application_name(APPLICATION_NAME)
        self.set_accels_for_action("win.fake-scan", ["<Alt>s"])

    def do_activate(self) -> None:
        window = self.get_active_window()
        if window is None:
            window = ScanOCRWindow(self)
        window.present()


def main() -> int:
    return ScanOCRApplication().run(None)
