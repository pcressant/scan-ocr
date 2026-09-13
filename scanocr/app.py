"""GTK4/libadwaita user interface for ScanOCR."""

from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk

from . import APPLICATION_ID, APPLICATION_NAME
from .dependencies import (
    DependencyProblem,
    RuntimeCapabilities,
    check_runtime_dependencies,
)
from .i18n import _, available_interface_languages, set_interface_language
from .model import Document, Page
from .page_ready import PageReadyEmitter
from .pipeline import PipelineError, ScannerSelectionRequired, ScanOptions, ScanPipeline
from .sane import ScannerCapabilities, ScannerDevice, discover_scanners, scanner_capabilities
from .settings import AppSettings, effective_interface_language

_NEW_PAGE_READY_ATTEMPTS = 40
_NEW_PAGE_READY_RETRY_MS = 25


class ScanOCRWindow(Adw.ApplicationWindow):
    """The phase-one list/detail window."""

    def __init__(
        self,
        application: Adw.Application,
        page_ready: PageReadyEmitter,
        settings: AppSettings,
        capabilities: RuntimeCapabilities,
        executor: ThreadPoolExecutor,
    ) -> None:
        super().__init__()
        self.set_application(application)
        self.set_title(APPLICATION_NAME)
        self.set_default_size(900, 620)

        self.document = Document()
        self.page_ready = page_ready
        self.settings = settings
        self.capabilities = capabilities
        self.executor = executor
        self.pipeline = ScanPipeline()
        self._session_device = ""
        self._scan_in_progress = False
        self._updating_page_list = False
        self._loading_text = False

        self.page_list = Gtk.ListBox()
        self.page_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.page_list.add_css_class("navigation-sidebar")
        self.page_list.update_property(
            [Gtk.AccessibleProperty.LABEL],
            [_("Pages")],
        )
        empty_label = Gtk.Label()
        empty_label.set_label(_("No scanned pages"))
        self.page_list.set_placeholder(empty_label)
        self.page_list.connect("row-selected", self._on_row_selected)
        self.page_list.connect("row-activated", self._on_row_activated)
        page_keys = Gtk.EventControllerKey()
        page_keys.connect("key-pressed", self._on_page_list_key_pressed)
        self.page_list.add_controller(page_keys)

        page_scroller = Gtk.ScrolledWindow()
        page_scroller.set_child(self.page_list)
        page_scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        page_scroller.set_min_content_width(220)
        self._remove_scroller_from_focus_chain(page_scroller)

        self.text_view = Gtk.TextView()
        self.text_view.set_editable(True)
        self.text_view.set_left_margin(18)
        self.text_view.set_right_margin(18)
        self.text_view.set_top_margin(18)
        self.text_view.set_bottom_margin(18)
        self.text_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.text_view.update_property(
            [Gtk.AccessibleProperty.LABEL],
            [_('OCR text for the selected page')],
        )
        self.text_view.set_sensitive(False)
        text_buffer = self.text_view.get_buffer()
        text_buffer.connect("changed", self._on_text_changed)
        text_buffer.connect("notify::cursor-position", self._on_cursor_position_changed)
        text_scroller = Gtk.ScrolledWindow()
        text_scroller.set_child(self.text_view)
        text_scroller.set_hexpand(True)
        text_scroller.set_vexpand(True)
        self._remove_scroller_from_focus_chain(text_scroller)

        split = Gtk.Paned()
        split.set_orientation(Gtk.Orientation.HORIZONTAL)
        split.set_start_child(page_scroller)
        split.set_end_child(text_scroller)
        split.set_position(250)
        split.set_shrink_start_child(False)

        header = Adw.HeaderBar()
        self.scan_button = Gtk.Button()
        self.scan_button.set_label(_("Scan"))
        self.scan_button.set_action_name("win.scan")
        self.scan_button.set_tooltip_text(_("Scan a page (Alt+S)"))
        header.pack_start(self.scan_button)

        page_menu = Gio.Menu()
        page_menu.append(_("Move Page Up"), "win.move-up")
        page_menu.append(_("Move Page Down"), "win.move-down")
        page_menu.append(_("Rotate Left"), "win.rotate-left")
        page_menu.append(_("Rotate Right"), "win.rotate-right")
        page_menu.append(_("Remove Selected Page"), "win.remove-selected")

        document_menu = Gio.Menu()
        document_menu.append(_("Remove Last Page"), "win.remove-last")
        document_menu.append(_("Clear Document…"), "win.clear-document")

        application_menu = Gio.Menu()
        application_menu.append(_("Preferences"), "app.preferences")
        application_menu.append(_("Keyboard Shortcuts"), "app.shortcuts")
        application_menu.append(_("Quit"), "app.quit")

        menu = Gio.Menu()
        menu.append_section(None, page_menu)
        menu.append_section(None, document_menu)
        menu.append_section(None, application_menu)
        menu_button = Gtk.MenuButton()
        menu_button.set_icon_name("open-menu-symbolic")
        menu_button.set_menu_model(menu)
        menu_button.set_tooltip_text(_("Main Menu"))
        header.pack_end(menu_button)

        toolbar_view = Adw.ToolbarView()
        toolbar_view.set_content(split)
        toolbar_view.add_top_bar(header)
        self.set_content(toolbar_view)

        self._actions: dict[str, Gio.SimpleAction] = {}
        self._add_action("scan", self._on_scan)
        self._add_action("switch-pane", self._on_switch_pane)
        self._add_action("move-up", self._on_move_up)
        self._add_action("move-down", self._on_move_down)
        self._add_action("rotate-left", self._on_rotate_left)
        self._add_action("rotate-right", self._on_rotate_right)
        self._add_action("remove-selected", self._on_remove_selected)
        self._add_action("remove-last", self._on_remove_last)
        self._add_action("clear-document", self._on_clear_document)
        self._update_action_states()

    @staticmethod
    def _remove_scroller_from_focus_chain(scroller: Gtk.ScrolledWindow) -> None:
        """Keep the redundant scroll container and bars out of Tab navigation."""

        scroller.set_focusable(False)
        horizontal = scroller.get_hscrollbar()
        vertical = scroller.get_vscrollbar()
        if horizontal is not None:
            horizontal.set_focusable(False)
        if vertical is not None:
            vertical.set_focusable(False)

    def _add_action(self, name: str, callback) -> None:
        action = Gio.SimpleAction.new(name, None)
        action.connect("activate", callback)
        self.add_action(action)
        self._actions[name] = action

    def _on_scan(self, _action: Gio.SimpleAction, _parameter: GLib.Variant | None) -> None:
        if self._scan_in_progress:
            return
        options = ScanOptions(
            preferred_device=self.settings.scanner_device,
            resolution=self.settings.scan_resolution,
            mode=self.settings.scan_mode,
            ocr_language=self.settings.effective_ocr_language(
                self.capabilities.tesseract_languages
            ),
            preprocess=self.settings.preprocess,
            auto_orientation=self.settings.auto_orientation,
        )
        self._start_scan(options)

    def _start_scan(self, options: ScanOptions) -> None:
        self._set_scan_busy(True)
        future = self.executor.submit(self.pipeline.scan, options, self._session_device)
        future.add_done_callback(
            lambda completed: GLib.idle_add(self._on_scan_finished, completed, options)
        )

    def _on_scan_finished(self, future: Future[Page], options: ScanOptions) -> bool:
        self._set_scan_busy(False)
        try:
            page = future.result()
        except ScannerSelectionRequired as error:
            self._ask_for_scanner(error.devices, options)
            return GLib.SOURCE_REMOVE
        except PipelineError as error:
            self._show_pipeline_error(error)
            return GLib.SOURCE_REMOVE
        except Exception as error:
            self._show_pipeline_error(PipelineError("scan", str(error)))
            return GLib.SOURCE_REMOVE

        self.document.add_page(page)
        self._rebuild_page_list()
        self._show_page(page)
        page.caret_offset = 0
        self.text_view.grab_focus()
        GLib.idle_add(
            self._reset_new_page_caret,
            page.id,
            _NEW_PAGE_READY_ATTEMPTS,
        )
        self._update_action_states()
        return GLib.SOURCE_REMOVE

    def _set_scan_busy(self, busy: bool) -> None:
        self._scan_in_progress = busy
        self._actions["scan"].set_enabled(not busy)
        self.scan_button.set_label(_("Scanning…") if busy else _("Scan"))
        self.scan_button.set_tooltip_text(
            _("Scanning and recognizing the page") if busy else _("Scan a page (Alt+S)")
        )

    def _ask_for_scanner(
        self, devices: tuple[ScannerDevice, ...], options: ScanOptions
    ) -> None:
        dialog = Adw.AlertDialog()
        dialog.set_heading(_("Select a Scanner"))
        dialog.set_body(
            _("The preferred scanner is unavailable. Select a scanner for this session.")
        )
        dialog.add_response("cancel", _("Cancel"))
        for index, device in enumerate(devices):
            dialog.add_response(f"scanner-{index}", device.name)
        dialog.set_close_response("cancel")

        def selected(_dialog: Adw.AlertDialog, response: str) -> None:
            if not response.startswith("scanner-"):
                return
            index = int(response.removeprefix("scanner-"))
            self._session_device = devices[index].device_id
            self._start_scan(options)

        dialog.connect("response", selected)
        dialog.present(self)

    def _show_pipeline_error(self, error: PipelineError) -> None:
        stage_names = {
            "acquisition": _("acquisition"),
            "orientation": _("image orientation"),
            "preprocessing": _("preprocessing"),
            "ocr": _("OCR"),
            "scan": _("scan processing"),
        }
        dialog = Adw.AlertDialog()
        dialog.set_heading(_("Scan Failed"))
        dialog.set_body(
            _("The {stage} step failed: {detail}").format(
                stage=stage_names.get(error.stage, error.stage),
                detail=error.detail,
            )
        )
        dialog.add_response("close", _("Close"))
        dialog.set_default_response("close")
        dialog.set_close_response("close")
        dialog.present(self)

    def _reset_new_page_caret(self, page_id: str, attempts: int) -> bool:
        """Force a new page to offset zero after GTK has applied focus."""

        if self.document.selected_page_id != page_id:
            return GLib.SOURCE_REMOVE

        self.text_view.grab_focus()
        text_buffer = self.text_view.get_buffer()
        text_buffer.place_cursor(text_buffer.get_start_iter())
        page = self.document.selected_page
        if page is not None:
            page.caret_offset = 0

        GLib.timeout_add(
            _NEW_PAGE_READY_RETRY_MS,
            self._emit_page_ready_if_stable,
            page_id,
            attempts,
        )
        return GLib.SOURCE_REMOVE

    def _emit_page_ready_if_stable(self, page_id: str, attempts: int) -> bool:
        """Emit only after the focused GTK editor still reports offset zero."""

        if self.document.selected_page_id != page_id:
            return GLib.SOURCE_REMOVE

        text_buffer = self.text_view.get_buffer()
        insert = text_buffer.get_insert()
        caret_offset = text_buffer.get_iter_at_mark(insert).get_offset()
        if self.text_view.has_focus() and caret_offset == 0:
            self.page_ready.emit(page_id)
            return GLib.SOURCE_REMOVE

        if attempts > 1:
            self.text_view.grab_focus()
            text_buffer.place_cursor(text_buffer.get_start_iter())
            GLib.timeout_add(
                _NEW_PAGE_READY_RETRY_MS,
                self._emit_page_ready_if_stable,
                page_id,
                attempts - 1,
            )
        else:
            print(
                _(
                    "Page {page_id} was not announced because its editor focus "
                    "or caret could not be initialized."
                ).format(page_id=page_id)
            )
        return GLib.SOURCE_REMOVE

    def _on_row_selected(self, _list_box: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
        if self._updating_page_list or row is None:
            return
        self._remember_current_caret()
        page = self.document.select(row.page_id)
        self._show_page(page)
        self._update_action_states()

    def _on_row_activated(self, _list_box: Gtk.ListBox, row: Gtk.ListBoxRow) -> None:
        if row.page_id != self.document.selected_page_id:
            self._remember_current_caret()
            self.document.select(row.page_id)
            self._show_page(self.document.selected_page)
        self.text_view.grab_focus()

    def _on_page_list_key_pressed(
        self,
        _controller: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        state: Gdk.ModifierType,
    ) -> bool:
        modifiers = state & Gtk.accelerator_get_default_mod_mask()
        if keyval == Gdk.KEY_Delete and modifiers == 0:
            self._on_remove_selected(None, None)
            return True
        return False

    def _on_text_changed(self, text_buffer: Gtk.TextBuffer) -> None:
        if self._loading_text or self.document.selected_page is None:
            return
        start, end = text_buffer.get_bounds()
        self.document.selected_page.text = text_buffer.get_text(start, end, True)

    def _on_cursor_position_changed(
        self,
        text_buffer: Gtk.TextBuffer,
        _property: object,
    ) -> None:
        if self._loading_text:
            return
        if self.document.selected_page is not None:
            insert = text_buffer.get_insert()
            self.document.selected_page.caret_offset = text_buffer.get_iter_at_mark(
                insert
            ).get_offset()

    def _remember_current_caret(self) -> None:
        page = self.document.selected_page
        if page is None:
            return
        text_buffer = self.text_view.get_buffer()
        page.caret_offset = text_buffer.get_iter_at_mark(text_buffer.get_insert()).get_offset()

    def _show_page(self, page: Page) -> None:
        self._loading_text = True
        self.text_view.set_sensitive(True)
        text_buffer = self.text_view.get_buffer()
        text_buffer.set_text(page.text)
        caret_offset = min(max(page.caret_offset, 0), text_buffer.get_char_count())
        text_buffer.place_cursor(text_buffer.get_iter_at_offset(caret_offset))
        self._loading_text = False

    def _on_switch_pane(
        self,
        _action: Gio.SimpleAction,
        _parameter: GLib.Variant | None,
    ) -> None:
        focus = self.get_focus()
        if focus is self.page_list or (
            focus is not None and focus.is_ancestor(self.page_list)
        ):
            if self.document.selected_page is not None:
                self._show_page(self.document.selected_page)
                self.text_view.grab_focus()
            return

        selected_row = self.page_list.get_selected_row()
        if selected_row is not None:
            self._remember_current_caret()
            selected_row.grab_focus()
        else:
            self.scan_button.grab_focus()

    def _focus_is_in_page_list(self) -> bool:
        focus = self.get_focus()
        return focus is self.page_list or (
            focus is not None and focus.is_ancestor(self.page_list)
        )

    def _focus_selected_row(self) -> None:
        row = self.page_list.get_selected_row()
        if row is not None:
            row.grab_focus()

    def _show_selected_or_empty(self) -> None:
        if self.document.selected_page is not None:
            self._show_page(self.document.selected_page)
            return
        self._loading_text = True
        self.text_view.get_buffer().set_text("")
        self.text_view.set_sensitive(False)
        self._loading_text = False

    def _on_move_up(self, _action: Gio.SimpleAction, _parameter: GLib.Variant | None) -> None:
        self._move_selected(-1)

    def _on_move_down(self, _action: Gio.SimpleAction, _parameter: GLib.Variant | None) -> None:
        self._move_selected(1)

    def _move_selected(self, offset: int) -> None:
        focus_list = self._focus_is_in_page_list()
        self._remember_current_caret()
        if not self.document.move_selected(offset):
            return
        self._rebuild_page_list()
        if focus_list:
            self._focus_selected_row()
        self._update_action_states()

    def _on_rotate_left(
        self, _action: Gio.SimpleAction, _parameter: GLib.Variant | None
    ) -> None:
        self._rotate_selected(clockwise=False)

    def _on_rotate_right(
        self, _action: Gio.SimpleAction, _parameter: GLib.Variant | None
    ) -> None:
        self._rotate_selected(clockwise=True)

    def _rotate_selected(self, clockwise: bool) -> None:
        focus_list = self._focus_is_in_page_list()
        changed = (
            self.document.rotate_selected_right()
            if clockwise
            else self.document.rotate_selected_left()
        )
        if not changed:
            return
        self._rebuild_page_list()
        if focus_list:
            self._focus_selected_row()
        self._update_action_states()

    def _on_remove_selected(
        self,
        _action: Gio.SimpleAction | None,
        _parameter: GLib.Variant | None,
    ) -> None:
        self._remember_current_caret()
        if self.document.remove_selected() is None:
            return
        self._rebuild_page_list()
        self._show_selected_or_empty()
        if self.document.selected_page is None:
            self.scan_button.grab_focus()
        else:
            self._focus_selected_row()
        self._update_action_states()

    def _on_remove_last(
        self, _action: Gio.SimpleAction, _parameter: GLib.Variant | None
    ) -> None:
        self._remember_current_caret()
        if self.document.remove_last() is None:
            return
        self._rebuild_page_list()
        self._show_selected_or_empty()
        if self.document.selected_page is None:
            self.scan_button.grab_focus()
        else:
            self._focus_selected_row()
        self._update_action_states()

    def _on_clear_document(
        self, _action: Gio.SimpleAction, _parameter: GLib.Variant | None
    ) -> None:
        if not self.document.pages:
            return
        dialog = Adw.AlertDialog()
        dialog.set_heading(_("Clear Document?"))
        dialog.set_body(_("This will permanently remove all pages and their edited text."))
        dialog.add_response("cancel", _("Cancel"))
        dialog.add_response("clear", _("Clear"))
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")
        dialog.set_response_appearance("clear", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.connect("response", self._on_clear_response)
        dialog.present(self)

    def _on_clear_response(self, _dialog: Adw.AlertDialog, response: str) -> None:
        if response != "clear":
            return
        self.document.clear()
        self._rebuild_page_list()
        self._show_selected_or_empty()
        GLib.idle_add(self._focus_scan_button)
        self._update_action_states()

    def _focus_scan_button(self) -> bool:
        self.scan_button.grab_focus()
        return GLib.SOURCE_REMOVE

    def _update_action_states(self) -> None:
        has_page = self.document.selected_page is not None
        has_pages = bool(self.document.pages)
        selected_index = self.document.selected_index
        self._actions["remove-selected"].set_enabled(has_page)
        self._actions["remove-last"].set_enabled(has_pages)
        self._actions["clear-document"].set_enabled(has_pages)
        self._actions["rotate-left"].set_enabled(has_page)
        self._actions["rotate-right"].set_enabled(has_page)
        self._actions["move-up"].set_enabled(selected_index is not None and selected_index > 0)
        self._actions["move-down"].set_enabled(
            selected_index is not None and selected_index < len(self.document.pages) - 1
        )

    def _rebuild_page_list(self) -> None:
        self._updating_page_list = True
        while row := self.page_list.get_first_child():
            self.page_list.remove(row)

        selected_row = None
        total = len(self.document.pages)
        for index, page in enumerate(self.document.pages, start=1):
            row = Gtk.ListBoxRow()
            row.set_selectable(True)
            row.set_activatable(True)
            row.page_id = page.id
            page_label = _("Page {position} of {total}").format(
                position=index,
                total=total,
            )
            orientation_label = _("Orientation: {degrees} degrees").format(
                degrees=page.orientation
            )
            row.update_property(
                [Gtk.AccessibleProperty.LABEL, Gtk.AccessibleProperty.DESCRIPTION],
                [page_label, orientation_label],
            )

            box = Gtk.Box()
            box.set_orientation(Gtk.Orientation.HORIZONTAL)
            box.set_spacing(12)
            box.set_margin_top(9)
            box.set_margin_bottom(9)
            box.set_margin_start(12)
            box.set_margin_end(12)
            box.append(Gtk.Image.new_from_icon_name("image-x-generic-symbolic"))

            labels = Gtk.Box()
            labels.set_orientation(Gtk.Orientation.VERTICAL)
            labels.set_spacing(2)
            title = Gtk.Label()
            title.set_label(page_label)
            title.set_xalign(0)
            orientation = Gtk.Label()
            orientation.set_label(orientation_label)
            orientation.set_xalign(0)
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


def _language_name(code: str) -> str:
    names = {
        "eng": _("English"),
        "fra": _("French"),
        "deu": _("German"),
        "spa": _("Spanish"),
        "ita": _("Italian"),
        "en": _("English"),
        "fr": _("French"),
        "de": _("German"),
        "es": _("Spanish"),
        "it": _("Italian"),
    }
    return names.get(code, code)


class PreferencesDialog(Adw.PreferencesDialog):
    """Small preferences surface backed directly by GSettings."""

    def __init__(
        self,
        settings: AppSettings,
        capabilities: RuntimeCapabilities,
        executor: ThreadPoolExecutor,
    ) -> None:
        super().__init__()
        self.set_title(_("Preferences"))
        self.settings = settings
        self.executor = executor
        self._scanner_devices: tuple[ScannerDevice, ...] = ()
        self._scanner_values: tuple[str, ...] = ("",)
        self._updating_scanner = False

        page = Adw.PreferencesPage()
        scanner_group = Adw.PreferencesGroup()
        scanner_group.set_title(_("Scanner"))

        self.scanner_row = Adw.ComboRow()
        self.scanner_row.set_title(_("Scanner"))
        self.scanner_row.set_model(Gtk.StringList.new([_("Discovering scanners…")]))
        self.scanner_row.set_sensitive(False)
        self.scanner_row.connect("notify::selected", self._on_scanner_selected)
        scanner_group.add(self.scanner_row)

        self.resolution_row = Adw.ComboRow()
        self.resolution_row.set_title(_("Resolution"))
        self._resolution_values: tuple[int, ...] = (settings.scan_resolution,)
        self._set_resolution_values(self._resolution_values)
        self.resolution_row.connect("notify::selected", self._on_resolution_selected)
        scanner_group.add(self.resolution_row)

        self.mode_row = Adw.ComboRow()
        self.mode_row.set_title(_("Mode"))
        self._mode_values: tuple[str, ...] = (settings.scan_mode,)
        self._set_mode_values(self._mode_values)
        self.mode_row.connect("notify::selected", self._on_mode_selected)
        scanner_group.add(self.mode_row)
        page.add(scanner_group)

        ocr_group = Adw.PreferencesGroup()
        ocr_group.set_title(_("OCR"))
        self.ocr_row = Adw.ComboRow()
        self.ocr_row.set_title(_("OCR Language"))
        self._ocr_languages = capabilities.tesseract_languages
        self.ocr_row.set_model(
            Gtk.StringList.new([_language_name(code) for code in self._ocr_languages])
        )
        effective_ocr = settings.effective_ocr_language(self._ocr_languages)
        self.ocr_row.set_selected(self._ocr_languages.index(effective_ocr))
        self.ocr_row.connect("notify::selected", self._on_ocr_selected)
        ocr_group.add(self.ocr_row)

        preprocess = Adw.SwitchRow()
        preprocess.set_title(_("Preprocessing"))
        preprocess.set_active(settings.preprocess)
        preprocess.connect(
            "notify::active",
            lambda row, _property: setattr(settings, "preprocess", row.get_active()),
        )
        ocr_group.add(preprocess)

        auto_orientation = Adw.SwitchRow()
        auto_orientation.set_title(_("Automatic Orientation"))
        auto_orientation.set_active(settings.auto_orientation)
        auto_orientation.connect(
            "notify::active",
            lambda row, _property: setattr(
                settings, "auto_orientation", row.get_active()
            ),
        )
        ocr_group.add(auto_orientation)
        page.add(ocr_group)

        interface_group = Adw.PreferencesGroup()
        interface_group.set_title(_("Interface"))
        interface_row = Adw.ComboRow()
        interface_row.set_title(_("Interface Language"))
        interface_row.set_subtitle(_("Applied after restarting ScanOCR"))
        self._interface_languages = ("", *available_interface_languages())
        interface_row.set_model(
            Gtk.StringList.new(
                [
                    _("System Default") if not code else _language_name(code)
                    for code in self._interface_languages
                ]
            )
        )
        configured_ui = settings.interface_language
        selected_ui = (
            self._interface_languages.index(configured_ui)
            if configured_ui in self._interface_languages
            else self._interface_languages.index("en")
        )
        interface_row.set_selected(selected_ui)
        interface_row.connect("notify::selected", self._on_interface_selected)
        interface_group.add(interface_row)
        page.add(interface_group)

        self.add(page)
        future = executor.submit(discover_scanners)
        future.add_done_callback(
            lambda completed: GLib.idle_add(self._on_scanners_discovered, completed)
        )

    def _on_scanners_discovered(self, future: Future[tuple[ScannerDevice, ...]]) -> bool:
        try:
            devices = future.result()
        except Exception as error:
            devices = ()
            self.scanner_row.set_subtitle(
                _("Scanner discovery failed: {detail}").format(detail=str(error))
            )
        else:
            self.scanner_row.set_subtitle(
                "" if devices else _("No scanners were found by SANE")
            )
        self._scanner_devices = devices
        labels = [_("No preferred scanner"), *(device.name for device in devices)]
        values = ["", *(device.device_id for device in devices)]
        preferred = self.settings.scanner_device
        if preferred and preferred not in values:
            values.append(preferred)
            labels.append(_("Unavailable scanner: {device}").format(device=preferred))
        self._scanner_values = tuple(values)
        self._updating_scanner = True
        self.scanner_row.set_model(Gtk.StringList.new(labels))
        selected = values.index(preferred) if preferred in values else 0
        self.scanner_row.set_selected(selected)
        self.scanner_row.set_sensitive(True)
        self._updating_scanner = False
        if preferred and any(device.device_id == preferred for device in devices):
            self._load_capabilities(preferred)
        return GLib.SOURCE_REMOVE

    def _on_scanner_selected(self, row: Adw.ComboRow, _property: object) -> None:
        if self._updating_scanner:
            return
        selected = row.get_selected()
        if selected == Gtk.INVALID_LIST_POSITION:
            return
        device_id = self._scanner_values[selected]
        self.settings.scanner_device = device_id
        if any(device.device_id == device_id for device in self._scanner_devices):
            self._load_capabilities(device_id)

    def _load_capabilities(self, device_id: str) -> None:
        future = self.executor.submit(scanner_capabilities, device_id)
        future.add_done_callback(
            lambda completed: GLib.idle_add(self._on_capabilities_loaded, completed)
        )

    def _on_capabilities_loaded(self, future: Future[ScannerCapabilities]) -> bool:
        try:
            capabilities = future.result()
        except Exception:
            return GLib.SOURCE_REMOVE
        self._set_resolution_values(capabilities.resolutions)
        self._set_mode_values(capabilities.modes)
        return GLib.SOURCE_REMOVE

    def _set_resolution_values(self, values: tuple[int, ...]) -> None:
        current = self.settings.scan_resolution
        self._resolution_values = values
        self.resolution_row.set_model(
            Gtk.StringList.new(
                [_("{resolution} dpi").format(resolution=value) for value in values]
            )
        )
        selected = values.index(current) if current in values else 0
        self.resolution_row.set_selected(selected)
        if current not in values:
            self.settings.scan_resolution = values[selected]

    def _set_mode_values(self, values: tuple[str, ...]) -> None:
        current = self.settings.scan_mode
        self._mode_values = values
        labels = {
            "Color": _("Color"),
            "Gray": _("Gray"),
            "Grayscale": _("Gray"),
            "Lineart": _("Black and White"),
            "Black & White": _("Black and White"),
        }
        self.mode_row.set_model(Gtk.StringList.new([labels.get(value, value) for value in values]))
        selected = values.index(current) if current in values else 0
        self.mode_row.set_selected(selected)
        if current not in values:
            self.settings.scan_mode = values[selected]

    def _on_resolution_selected(self, row: Adw.ComboRow, _property: object) -> None:
        selected = row.get_selected()
        if selected != Gtk.INVALID_LIST_POSITION and selected < len(self._resolution_values):
            self.settings.scan_resolution = self._resolution_values[selected]

    def _on_mode_selected(self, row: Adw.ComboRow, _property: object) -> None:
        selected = row.get_selected()
        if selected != Gtk.INVALID_LIST_POSITION and selected < len(self._mode_values):
            self.settings.scan_mode = self._mode_values[selected]

    def _on_ocr_selected(self, row: Adw.ComboRow, _property: object) -> None:
        selected = row.get_selected()
        if selected != Gtk.INVALID_LIST_POSITION:
            self.settings.ocr_language = self._ocr_languages[selected]

    def _on_interface_selected(self, row: Adw.ComboRow, _property: object) -> None:
        selected = row.get_selected()
        if selected != Gtk.INVALID_LIST_POSITION:
            self.settings.interface_language = self._interface_languages[selected]


class ScanOCRApplication(Adw.Application):
    def __init__(self) -> None:
        super().__init__()
        self.set_application_id(APPLICATION_ID)
        self.page_ready: PageReadyEmitter | None = None
        self.settings: AppSettings | None = None
        self.capabilities: RuntimeCapabilities | None = None
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="scanocr")
        self._dependency_window: Adw.ApplicationWindow | None = None

    def do_startup(self) -> None:
        Adw.Application.do_startup(self)
        GLib.set_application_name(APPLICATION_NAME)
        self.settings = AppSettings()
        language = effective_interface_language(
            self.settings.interface_language,
            available_interface_languages(),
        )
        set_interface_language(language)
        self.capabilities = check_runtime_dependencies()
        connection = self.get_dbus_connection()
        if connection is None:
            raise RuntimeError(_("ScanOCR requires a D-Bus session connection"))
        self.page_ready = PageReadyEmitter(connection)
        self.set_accels_for_action("win.scan", ["<Alt>s"])
        self.set_accels_for_action("win.switch-pane", ["F6"])
        self.set_accels_for_action("win.move-up", ["<Alt>Up"])
        self.set_accels_for_action("win.move-down", ["<Alt>Down"])
        self.set_accels_for_action("win.rotate-left", ["<Alt>Left"])
        self.set_accels_for_action("win.rotate-right", ["<Alt>Right"])
        self.set_accels_for_action("app.quit", ["<Control>q"])
        self.set_accels_for_action("app.shortcuts", ["<Control>question"])

        preferences = Gio.SimpleAction.new("preferences", None)
        preferences.connect("activate", self._on_preferences)
        self.add_action(preferences)

        shortcuts = Gio.SimpleAction.new("shortcuts", None)
        shortcuts.connect("activate", self._on_shortcuts)
        self.add_action(shortcuts)

        quit_action = Gio.SimpleAction.new("quit", None)
        quit_action.connect("activate", self._on_quit)
        self.add_action(quit_action)

    def _on_preferences(
        self,
        _action: Gio.SimpleAction,
        _parameter: GLib.Variant | None,
    ) -> None:
        if self.settings is None or self.capabilities is None:
            return
        dialog = PreferencesDialog(self.settings, self.capabilities, self.executor)
        dialog.present(self.get_active_window())

    def _on_shortcuts(
        self,
        _action: Gio.SimpleAction,
        _parameter: GLib.Variant | None,
    ) -> None:
        dialog = Adw.AlertDialog()
        dialog.set_heading(_("Keyboard Shortcuts"))
        dialog.set_body(
            _(
                "Scan: Alt+S\n"
                "Switch between pages and text: F6\n"
                "Open selected page: Enter\n"
                "Move page: Alt+Up / Alt+Down\n"
                "Rotate page: Alt+Left / Alt+Right\n"
                "Remove selected page: Delete\n"
                "Quit: Ctrl+Q"
            )
        )
        dialog.add_response("close", _("Close"))
        dialog.set_default_response("close")
        dialog.set_close_response("close")
        dialog.present(self.get_active_window())

    def _on_quit(
        self,
        _action: Gio.SimpleAction,
        _parameter: GLib.Variant | None,
    ) -> None:
        self.quit()

    def do_activate(self) -> None:
        if self.capabilities is None or self.settings is None:
            raise RuntimeError(_("Application startup was not initialized"))
        if not self.capabilities.ready:
            self._show_dependency_error(self.capabilities.problems)
            return
        window = self.get_active_window()
        if window is None:
            if self.page_ready is None:
                raise RuntimeError(_("The PageReady interface was not initialized"))
            window = ScanOCRWindow(
                self,
                self.page_ready,
                self.settings,
                self.capabilities,
                self.executor,
            )
        window.present()

    def _show_dependency_error(self, problems: tuple[DependencyProblem, ...]) -> None:
        if self._dependency_window is None:
            self._dependency_window = Adw.ApplicationWindow(application=self)
            self._dependency_window.set_title(APPLICATION_NAME)
            self._dependency_window.set_default_size(600, 360)
            self._dependency_window.present()
        descriptions = []
        for problem in problems:
            if problem.reason == "not-found":
                descriptions.append(_("• {component} was not found").format(component=problem.component))
            elif problem.component == "eng":
                descriptions.append(_('• Tesseract language "eng" is not installed'))
            elif problem.component == "tesseract-languages":
                descriptions.append(_("• Tesseract languages could not be queried"))
            else:
                descriptions.append(
                    _("• {component} could not be invoked").format(component=problem.component)
                )
        dialog = Adw.AlertDialog()
        dialog.set_heading(_("ScanOCR Cannot Start"))
        dialog.set_body(
            _(
                "ScanOCR cannot start because required components are missing:\n\n"
                "{problems}\n\nInstall the missing components and restart ScanOCR."
            ).format(problems="\n".join(descriptions))
        )
        dialog.add_response("quit", _("Quit"))
        dialog.set_default_response("quit")
        dialog.set_close_response("quit")
        dialog.connect("response", lambda *_args: self.quit())
        dialog.present(self._dependency_window)

    def do_shutdown(self) -> None:
        self.executor.shutdown(wait=False, cancel_futures=True)
        if self.page_ready is not None:
            self.page_ready.close()
            self.page_ready = None
        Adw.Application.do_shutdown(self)


def main() -> int:
    GLib.set_prgname(APPLICATION_NAME)
    return ScanOCRApplication().run(None)
