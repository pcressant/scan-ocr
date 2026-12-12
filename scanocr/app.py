"""GTK4/libadwaita user interface for ScanOCR."""

from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
import sys
from dataclasses import replace
from typing import Callable, Iterable
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, GObject, Gtk, Pango

from . import APPLICATION_ID, APPLICATION_NAME
from .dependencies import (
    DependencyProblem,
    RuntimeCapabilities,
    check_runtime_dependencies,
)
from .export import document_text, oriented_image, page_png, pdf_chunks, printable_pages
from .i18n import _, available_interface_languages, set_interface_language
from .model import Document, Page
from .page_ready import PageReadyEmitter
from .pipeline import (
    PipelineError,
    ScanCancelled,
    ScannerSelectionRequired,
    ScanOptions,
    ScanPipeline,
)
from .pnm import to_display_samples
from .printing import PagePrinter, PrinterDiscovery
from .sane import ScannerCapabilities, ScannerDevice, discover_scanners, scanner_capabilities
from .settings import (
    AppSettings,
    clamped_window_size,
    effective_interface_language,
    effective_printer,
    white_point,
)
from .text_layout import PageSpan, build_layout, page_index_at
from .user_guide import user_guide_path

WHITENING_LEVELS = ("off", "light", "strong")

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
        image_executor: ThreadPoolExecutor,
        *,
        pipeline: ScanPipeline | None = None,
    ) -> None:
        super().__init__()
        self.set_application(application)
        self.set_title(APPLICATION_NAME)
        # The default size is also the size GTK restores after unmaximizing,
        # so both parts of the remembered geometry are applied together here.
        self.set_default_size(*clamped_window_size(settings.window_width, settings.window_height))
        if settings.window_maximized:
            self.maximize()

        self.document = Document()
        self.page_ready = page_ready
        self.settings = settings
        self.capabilities = capabilities
        self.executor = executor
        self.image_executor = image_executor
        self._preview_key: tuple[str, str, int, float] | None = None
        self._printers: list[PagePrinter] = []
        self._printer_discoveries: list[PrinterDiscovery] = []
        self.pipeline = pipeline if pipeline is not None else ScanPipeline()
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
            [_("OCR text")],
        )
        self.text_view.set_sensitive(False)
        text_buffer = self.text_view.get_buffer()
        text_buffer.create_tag(
            "page-heading", weight=Pango.Weight.BOLD, pixels_above_lines=12
        )
        # Page start marks, in document order: (heading start, body start).
        self._page_marks: dict[str, tuple[Gtk.TextMark, Gtk.TextMark]] = {}
        text_buffer.connect("insert-text", self._on_insert_text)
        text_buffer.connect("delete-range", self._on_delete_range)
        text_buffer.connect("changed", self._on_text_changed)
        text_buffer.connect("notify::cursor-position", self._on_cursor_position_changed)
        text_scroller = Gtk.ScrolledWindow()
        text_scroller.set_child(self.text_view)
        text_scroller.set_hexpand(True)
        text_scroller.set_vexpand(True)
        self._remove_scroller_from_focus_chain(text_scroller)

        self.preview = Gtk.Picture()
        self.preview.set_content_fit(Gtk.ContentFit.CONTAIN)
        self.preview.set_can_shrink(True)
        self.preview.set_focusable(False)
        self.preview.set_size_request(240, -1)
        preview_click = Gtk.GestureClick()
        preview_click.set_button(Gdk.BUTTON_SECONDARY)
        preview_click.connect("pressed", self._on_preview_secondary_click)
        self.preview.add_controller(preview_click)

        detail_split = Gtk.Paned()
        detail_split.set_orientation(Gtk.Orientation.HORIZONTAL)
        detail_split.set_start_child(text_scroller)
        detail_split.set_end_child(self.preview)
        detail_split.set_position(520)
        detail_split.set_shrink_start_child(False)
        detail_split.set_shrink_end_child(False)

        split = Gtk.Paned()
        split.set_orientation(Gtk.Orientation.HORIZONTAL)
        split.set_start_child(page_scroller)
        split.set_end_child(detail_split)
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
        page_menu.append(_("Save Page as PNG…"), "win.save-png")
        page_menu.append(_("Print Page…"), "win.print-page")

        document_menu = Gio.Menu()
        document_menu.append(_("Import PDF…"), "win.import-pdf")
        document_menu.append(_("Remove Last Page"), "win.remove-last")
        document_menu.append(_("Clear Document…"), "win.clear-document")
        document_menu.append(_("Export Text…"), "win.export-text")
        document_menu.append(_("Export Images as PDF…"), "win.export-pdf")
        document_menu.append(_("Print Document…"), "win.print-document")

        rotation_menu = Gio.Menu()
        for degrees in (0, 90, 180, 270):
            item = Gio.MenuItem.new(_("{degrees}°").format(degrees=degrees), None)
            item.set_action_and_target_value(
                "win.orientation", GLib.Variant.new_int32(degrees)
            )
            rotation_menu.append_item(item)
        self.image_menu = Gio.Menu()
        self.image_menu.append_submenu(_("Rotation"), rotation_menu)
        self.image_menu.append(_("Open"), "win.open-image")
        self.image_menu.append(_("Print…"), "win.print-page")
        self.image_menu.append(_("Save…"), "win.save-png")

        application_menu = Gio.Menu()
        application_menu.append(_("Preferences"), "app.preferences")
        application_menu.append(_("Keyboard Shortcuts"), "app.shortcuts")
        application_menu.append(_("User Manual"), "app.help")
        application_menu.append(_("Quit"), "app.quit")

        menu = Gio.Menu()
        menu.append_section(None, page_menu)
        menu.append_section(None, document_menu)
        menu.append_section(None, application_menu)
        menu_button = Gtk.MenuButton()
        menu_button.set_icon_name("open-menu-symbolic")
        menu_button.set_menu_model(menu)
        menu_button.set_tooltip_text(_("Main Menu"))
        # F10 opens the primary menu of the window, as in other GNOME applications.
        menu_button.set_primary(True)
        header.pack_end(menu_button)

        toolbar_view = Adw.ToolbarView()
        toolbar_view.set_content(split)
        toolbar_view.add_top_bar(header)
        self.toast_overlay = Adw.ToastOverlay()
        self.toast_overlay.set_child(toolbar_view)
        self.set_content(self.toast_overlay)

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
        self._add_action("export-text", self._on_export_text)
        self._add_action("save-png", self._on_save_png)
        self._add_action("export-pdf", self._on_export_pdf)
        self._add_action("print-page", self._on_print_page)
        self._add_action("print-document", self._on_print_document)
        self._add_action("open-image", self._on_open_image)
        orientation = Gio.SimpleAction.new_stateful(
            "orientation", GLib.VariantType.new("i"), GLib.Variant.new_int32(0)
        )
        orientation.connect("change-state", self._on_orientation_change_state)
        self.add_action(orientation)
        self._actions["orientation"] = orientation
        self._image_popover: Gtk.PopoverMenu | None = None
        self._add_action("cancel-scan", self._on_cancel_scan)
        self._add_action("next-page", self._on_next_page)
        self._add_action("previous-page", self._on_previous_page)
        self._add_action("import-pdf", self._on_import_pdf)
        self._pending_imports: list[str] = []
        # Report of the latest PDF import, shown on the first imported page heading.
        self._heading_notes: dict[str, str] = {}
        self._progress_toast: Adw.Toast | None = None
        self._working_in_text = False
        self._work_shut_down = False
        self._window_state_saved = False
        self.connect("notify::focus-widget", self._on_focus_widget_changed)
        self.connect("close-request", self._on_close_request)
        window_keys = Gtk.EventControllerKey()
        # Bubble phase: dialogs, popovers, and menus handle Escape first.
        window_keys.set_propagation_phase(Gtk.PropagationPhase.BUBBLE)
        window_keys.connect("key-pressed", self._on_window_key_pressed)
        self.add_controller(window_keys)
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
        self._start_scan(self._scan_options())

    def _scan_options(self) -> ScanOptions:
        return ScanOptions(
            preferred_device=self.settings.scanner_device,
            resolution=self.settings.scan_resolution,
            mode=self.settings.scan_mode,
            ocr_language=self.settings.effective_ocr_language(
                self.capabilities.tesseract_languages
            ),
            preprocess=self.settings.preprocess,
            auto_orientation=self.settings.auto_orientation,
        )

    def _on_import_pdf(
        self, _action: Gio.SimpleAction, _parameter: GLib.Variant | None
    ) -> None:
        focus = self.get_focus()
        file_filter = Gtk.FileFilter()
        file_filter.set_name(_("PDF documents"))
        file_filter.add_mime_type("application/pdf")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(file_filter)
        dialog = Gtk.FileDialog()
        dialog.set_title(_("Import PDF"))
        dialog.set_modal(True)
        dialog.set_filters(filters)
        dialog.set_default_filter(file_filter)

        def chosen(file_dialog: Gtk.FileDialog, result: Gio.AsyncResult) -> None:
            try:
                pdf = file_dialog.open_finish(result)
            except GLib.Error:
                pdf = None
            self._restore_focus(focus)
            if pdf is not None:
                self.import_pdf_file(pdf)

        dialog.open(self, None, chosen)

    def import_pdf_file(self, pdf: Gio.File) -> None:
        """Import a PDF now, or after the running scan or import."""

        path = pdf.get_path()
        if path is None:
            self._show_export_error(
                _("PDF Import Unavailable"),
                _("Only local PDF files can be imported: {uri}").format(uri=pdf.get_uri()),
            )
            return
        if not self.capabilities.pdf_import_available:
            self._show_export_error(
                _("PDF Import Unavailable"),
                _("PDF import needs the pdfinfo and pdftoppm commands from Poppler."),
            )
            return
        self._pending_imports.append(path)
        if self._scan_in_progress:
            self.toast_overlay.add_toast(
                Adw.Toast.new(_("The PDF will be imported after the current task."))
            )
            return
        self._start_next_import()

    def _start_next_import(self) -> bool:
        if self._scan_in_progress or not self._pending_imports:
            return GLib.SOURCE_REMOVE
        path = self._pending_imports.pop(0)
        options = self._scan_options()
        self.pipeline.reset_cancellation()
        self._set_scan_busy(True, importing=True)
        self._show_progress(
            _("Importing {name}… Press Escape to cancel.").format(name=Path(path).name)
        )
        future = self.executor.submit(self._import_pages, path, options)
        future.add_done_callback(
            lambda completed: GLib.idle_add(
                self._on_import_finished, completed, path, options.auto_orientation
            )
        )
        return GLib.SOURCE_REMOVE

    def _import_pages(self, path: str, options: ScanOptions) -> list[Page]:
        """Worker thread: recognize every page; keep none unless all succeed."""

        pages: list[Page] = []
        try:
            total = self.pipeline.pdf_page_count(path)
            for number in range(1, total + 1):
                pages.append(self.pipeline.import_pdf_page(path, number, options))
                GLib.idle_add(self._on_import_progress, number, total)
        except BaseException:
            for page in pages:
                self.pipeline.discard_page_files(page.id)
            raise
        return pages

    def _on_import_progress(self, number: int, total: int) -> bool:
        if self._scan_in_progress:
            self._show_progress(
                _("Page {position} of {total} recognized").format(position=number, total=total)
            )
        return GLib.SOURCE_REMOVE

    def _show_progress(self, message: str) -> None:
        """Replace the previous progress message instead of queueing many toasts."""

        if self._progress_toast is not None:
            self._progress_toast.dismiss()
        self._progress_toast = Adw.Toast.new(message)
        self._progress_toast.set_priority(Adw.ToastPriority.HIGH)
        self.toast_overlay.add_toast(self._progress_toast)

    def _import_report(self, name: str, pages: list[Page], auto_orientation: bool) -> str:
        if not auto_orientation:
            return _("Import of {name}: automatic orientation is off").format(name=name)
        turned = [
            _("{page} ({degrees} degrees)").format(page=number, degrees=page.orientation)
            for number, page in enumerate(pages, start=1)
            if page.orientation
        ]
        if not turned:
            return _("Import of {name}: no page needed turning").format(name=name)
        return _("Import of {name}: PDF pages turned upright: {pages}").format(
            name=name, pages=", ".join(turned)
        )

    def _on_import_finished(
        self, future: Future[list[Page]], path: str, auto_orientation: bool
    ) -> bool:
        self._set_scan_busy(False)
        if self._progress_toast is not None:
            self._progress_toast.dismiss()
            self._progress_toast = None
        try:
            pages = future.result()
        except ScanCancelled:
            self.toast_overlay.add_toast(Adw.Toast.new(_("Import cancelled")))
            pages = []
        except PipelineError as error:
            self._show_pipeline_error(error)
            pages = []
        except Exception as error:
            self._show_pipeline_error(PipelineError("import", str(error)))
            pages = []

        if pages:
            self._heading_notes = {
                pages[0].id: self._import_report(Path(path).name, pages, auto_orientation)
            }
            for page in pages:
                self.document.add_page(page)
            first = pages[0]
            self.document.select(first.id)
            self._rebuild_page_list()
            first.caret_offset = 0
            self._rebuild_text()
            self._place_caret_at_page_start(first.id)
            self.text_view.grab_focus()
            # Say All starts at the first imported page and continues to the end.
            GLib.idle_add(self._reset_new_page_caret, first.id, _NEW_PAGE_READY_ATTEMPTS)
            self._update_action_states()
        GLib.idle_add(self._start_next_import)
        return GLib.SOURCE_REMOVE

    def _start_scan(self, options: ScanOptions) -> None:
        self.pipeline.reset_cancellation()
        self._set_scan_busy(True)
        self.toast_overlay.add_toast(Adw.Toast.new(_("Scanning… Press Escape to cancel.")))
        future = self.executor.submit(self.pipeline.scan, options, self._session_device)
        future.add_done_callback(
            lambda completed: GLib.idle_add(self._on_scan_finished, completed, options)
        )

    def _on_scan_finished(self, future: Future[Page], options: ScanOptions) -> bool:
        self._set_scan_busy(False)
        try:
            page = future.result()
        except ScanCancelled:
            self.toast_overlay.add_toast(Adw.Toast.new(_("Scan cancelled")))
            GLib.idle_add(self._start_next_import)
            return GLib.SOURCE_REMOVE
        except ScannerSelectionRequired as error:
            self._ask_for_scanner(error.devices, options)
            return GLib.SOURCE_REMOVE
        except PipelineError as error:
            self._show_pipeline_error(error)
            GLib.idle_add(self._start_next_import)
            return GLib.SOURCE_REMOVE
        except Exception as error:
            self._show_pipeline_error(PipelineError("scan", str(error)))
            GLib.idle_add(self._start_next_import)
            return GLib.SOURCE_REMOVE

        self._heading_notes.clear()
        self.document.add_page(page)
        self._rebuild_page_list()
        page.caret_offset = 0
        self._rebuild_text()
        self._place_caret_at_page_start(page.id)
        self.text_view.grab_focus()
        GLib.idle_add(
            self._reset_new_page_caret,
            page.id,
            _NEW_PAGE_READY_ATTEMPTS,
        )
        self._update_action_states()
        GLib.idle_add(self._start_next_import)
        return GLib.SOURCE_REMOVE

    def _set_scan_busy(self, busy: bool, importing: bool = False) -> None:
        self._scan_in_progress = busy
        self._actions["scan"].set_enabled(not busy)
        self._actions["cancel-scan"].set_enabled(busy)
        self._actions["import-pdf"].set_enabled(
            self.capabilities.pdf_import_available and not busy
        )
        # The focused button keeps its focus: it switches to cancelling the task.
        self.scan_button.set_action_name("win.cancel-scan" if busy else "win.scan")
        if not busy:
            label, tooltip = _("Scan"), _("Scan a page (Alt+S)")
        elif importing:
            label, tooltip = _("Cancel Import"), _("Cancel the import (Escape)")
        else:
            label, tooltip = _("Cancel Scan"), _("Cancel the scan (Escape)")
        self.scan_button.set_label(label)
        self.scan_button.set_tooltip_text(tooltip)

    def _on_cancel_scan(
        self, _action: Gio.SimpleAction | None, _parameter: GLib.Variant | None
    ) -> None:
        if self._scan_in_progress:
            self.pipeline.cancel()

    def _on_window_key_pressed(
        self,
        _controller: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        state: Gdk.ModifierType,
    ) -> bool:
        modifiers = state & Gtk.accelerator_get_default_mod_mask()
        if keyval == Gdk.KEY_Escape and modifiers == 0 and self._scan_in_progress:
            self._on_cancel_scan(None, None)
            return True
        return False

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
                GLib.idle_add(self._start_next_import)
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
            "import": _("PDF import"),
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
        """Force the caret to the new page start after GTK has applied focus."""

        if self.document.selected_page_id != page_id:
            return GLib.SOURCE_REMOVE

        self.text_view.grab_focus()
        self._place_caret_at_page_start(page_id)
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

    def _editor_has_focus(self) -> bool:
        """The single focus reading behind the emission rule, so tests can drive it."""

        return self.text_view.has_focus()

    def _emit_page_ready_if_stable(self, page_id: str, attempts: int) -> bool:
        """Emit only after the focused GTK editor still reports the page start."""

        if self.document.selected_page_id != page_id or page_id not in self._page_marks:
            return GLib.SOURCE_REMOVE

        text_buffer = self.text_view.get_buffer()
        insert = text_buffer.get_insert()
        caret_offset = text_buffer.get_iter_at_mark(insert).get_offset()
        page_start = self._page_start_offset(page_id)
        if self._editor_has_focus() and caret_offset == page_start:
            self.page_ready.emit(page_id, page_start)
            return GLib.SOURCE_REMOVE

        if attempts > 1:
            self.text_view.grab_focus()
            self._place_caret_at_page_start(page_id)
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
        page = self.document.select(row.page_id)
        self._show_page(page)
        self._update_action_states()

    def _on_row_activated(self, _list_box: Gtk.ListBox, row: Gtk.ListBoxRow) -> None:
        if row.page_id != self.document.selected_page_id:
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
        if (keyval == Gdk.KEY_Menu and modifiers == 0) or (
            keyval == Gdk.KEY_F10 and modifiers == Gdk.ModifierType.SHIFT_MASK
        ):
            row = self.page_list.get_selected_row()
            if row is None or self._selected_image_page() is None:
                return False
            valid, bounds = row.compute_bounds(self.page_list)
            rectangle = Gdk.Rectangle()
            if valid:
                rectangle.x = int(bounds.get_x())
                rectangle.y = int(bounds.get_y())
                rectangle.width = int(bounds.get_width())
                rectangle.height = int(bounds.get_height())
            self._popup_image_menu(self.page_list, rectangle, focus_row=True)
            return True
        return False

    def _on_preview_secondary_click(
        self, gesture: Gtk.GestureClick, _presses: int, x: float, y: float
    ) -> None:
        if self._selected_image_page() is None:
            return
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        rectangle = Gdk.Rectangle()
        rectangle.x, rectangle.y, rectangle.width, rectangle.height = int(x), int(y), 1, 1
        self._popup_image_menu(self.preview, rectangle, focus_row=False)

    def _popup_image_menu(
        self, parent: Gtk.Widget, rectangle: Gdk.Rectangle, focus_row: bool
    ) -> None:
        """Open the image menu on a widget that list rebuilds never destroy."""

        if self._image_popover is not None:
            self._image_popover.popdown()
        focus = self.get_focus()
        popover = Gtk.PopoverMenu.new_from_model(self.image_menu)
        popover.set_parent(parent)
        popover.set_has_arrow(False)
        popover.set_pointing_to(rectangle)

        def restore() -> bool:
            popover.unparent()
            if self._image_popover is popover:
                self._image_popover = None
            if focus_row:
                self._focus_selected_row()
            else:
                self._restore_focus(focus)
            return GLib.SOURCE_REMOVE

        popover.connect("closed", lambda _popover: GLib.idle_add(restore))
        self._image_popover = popover
        popover.popup()

    def _on_orientation_change_state(
        self, action: Gio.SimpleAction, value: GLib.Variant
    ) -> None:
        degrees = value.get_int32()
        if degrees not in (0, 90, 180, 270):
            return
        if self.document.set_selected_orientation(degrees):
            self._rebuild_page_list()
        self._update_action_states()

    def _on_focus_widget_changed(self, _window: Gtk.Window, _property: object) -> None:
        focus = self.get_focus()
        if focus is self.text_view:
            self._working_in_text = True
        elif focus is not None and (focus is self.page_list or focus.is_ancestor(self.page_list)):
            self._working_in_text = False

    def _on_next_page(self, _action: Gio.SimpleAction, _parameter: GLib.Variant | None) -> None:
        self._go_to_adjacent_page(1)

    def _on_previous_page(
        self, _action: Gio.SimpleAction, _parameter: GLib.Variant | None
    ) -> None:
        self._go_to_adjacent_page(-1)

    def _go_to_adjacent_page(self, step: int) -> None:
        """Put the caret on the heading of the next or previous page."""

        spans = self._page_spans()
        location = self._caret_location()
        if len(spans) < 2 or location is None:
            self.text_view.error_bell()
            return
        index = next(i for i, span in enumerate(spans) if span.page_id == location[0])
        target = index + step
        if not 0 <= target < len(spans):
            self.text_view.error_bell()
            return
        self.text_view.grab_focus()
        self._place_caret_at_page_start(spans[target].page_id)

    def _on_close_request(self, _window: Gtk.Window) -> bool:
        self.save_window_state()
        self.shutdown_work()
        return False

    def save_window_state(self) -> None:
        """Record the geometry once, while the surface still reports it.

        A maximized or fullscreen toplevel keeps the restored size in its
        default size, but that state arrives asynchronously on Wayland, so the
        size is only written when the window is neither.
        """

        if self._window_state_saved:
            return
        self._window_state_saved = True
        maximized = self.is_maximized()
        if not maximized and not self.is_fullscreen():
            width, height = clamped_window_size(*self.get_default_size())
            self.settings.window_width = width
            self.settings.window_height = height
        self.settings.window_maximized = maximized
        self.settings.flush()

    def shutdown_work(self) -> None:
        """Stop a running scan and delete scanned originals and temporary copies."""

        if self._work_shut_down:
            return
        self._work_shut_down = True
        self.pipeline.close()

    def _page_spans(self) -> tuple[PageSpan, ...]:
        """Current page spans, following the marks through user edits."""

        text_buffer = self.text_view.get_buffer()
        if len(self._page_marks) != len(self.document.pages) or any(
            page.id not in self._page_marks for page in self.document.pages
        ):
            # Pages were added or removed since the text was built.
            return ()
        marks = [self._page_marks[page.id] for page in self.document.pages]
        offsets = [
            (
                text_buffer.get_iter_at_mark(head).get_offset(),
                text_buffer.get_iter_at_mark(body).get_offset(),
            )
            for head, body in marks
        ]
        if any(later[0] < earlier[1] for earlier, later in zip(offsets, offsets[1:])):
            # The page order changed since the marks were created.
            return ()
        spans = []
        for index, page in enumerate(self.document.pages):
            heading_start, body_start = offsets[index]
            body_end = (
                offsets[index + 1][0]
                if index + 1 < len(offsets)
                else text_buffer.get_char_count()
            )
            spans.append(PageSpan(page.id, heading_start, body_start, body_end))
        return tuple(spans)

    def _heading(self, position: int) -> str:
        return _("Page {position}").format(position=position)

    def _rebuild_text(self) -> None:
        """Show every page as one continuous text, keeping the caret's page position."""

        text_buffer = self.text_view.get_buffer()
        location = self._caret_location()
        for head, body in self._page_marks.values():
            text_buffer.delete_mark(head)
            text_buffer.delete_mark(body)
        self._page_marks.clear()

        text, spans = build_layout(self.document.pages, self._heading, self._heading_notes)
        self._loading_text = True
        text_buffer.begin_irreversible_action()
        text_buffer.set_text(text)
        text_buffer.end_irreversible_action()
        for index, span in enumerate(spans):
            head = text_buffer.create_mark(
                None, text_buffer.get_iter_at_offset(span.heading_start), index == 0
            )
            body = text_buffer.create_mark(
                None, text_buffer.get_iter_at_offset(span.body_start), True
            )
            self._page_marks[span.page_id] = (head, body)
            if span.body_start > span.heading_start:
                text_buffer.apply_tag_by_name(
                    "page-heading",
                    text_buffer.get_iter_at_offset(span.heading_start + (1 if index else 0)),
                    text_buffer.get_iter_at_offset(span.body_start),
                )
        self.text_view.set_sensitive(bool(spans))
        self._loading_text = False

        if location is not None and location[0] in self._page_marks:
            self._place_caret(*location, scroll=False)
        elif self.document.selected_page is not None:
            page = self.document.selected_page
            self._place_caret(page.id, page.caret_offset, scroll=False)

    def _caret_location(self) -> tuple[str, int] | None:
        """Return the caret page and its offset within that page's body."""

        spans = self._page_spans()
        if not spans:
            return None
        text_buffer = self.text_view.get_buffer()
        caret = text_buffer.get_iter_at_mark(text_buffer.get_insert()).get_offset()
        span = spans[page_index_at(spans, caret)]
        return span.page_id, max(0, caret - span.body_start)

    def _place_caret(self, page_id: str, body_offset: int, scroll: bool = True) -> None:
        span = next((span for span in self._page_spans() if span.page_id == page_id), None)
        if span is None:
            return
        offset = min(span.body_start + max(body_offset, 0), span.body_end)
        self._place_caret_at_offset(offset, scroll)

    def _page_start_offset(self, page_id: str) -> int:
        """The first character of the page heading, or of its text for one page."""

        spans = self._page_spans()
        for index, span in enumerate(spans):
            if span.page_id == page_id:
                return span.heading_start + (1 if index and len(spans) > 1 else 0)
        return 0

    def _place_caret_at_page_start(self, page_id: str) -> None:
        self._place_caret_at_offset(self._page_start_offset(page_id), scroll=True)

    def _place_caret_at_offset(self, offset: int, scroll: bool) -> None:
        text_buffer = self.text_view.get_buffer()
        text_buffer.place_cursor(text_buffer.get_iter_at_offset(offset))
        if scroll:
            self.text_view.scroll_to_mark(text_buffer.get_insert(), 0.0, True, 0.0, 0.0)

    def _protected_heading_hit(self, start: int, end: int | None) -> bool:
        """Whether an insertion (end is None) or deletion touches a page heading."""

        spans = self._page_spans()
        if not any(span.body_start > span.heading_start for span in spans):
            return False
        for index, span in enumerate(spans):
            if end is None:
                if index == 0 and start < span.body_start:
                    return True
                if index and span.heading_start < start < span.body_start:
                    return True
            elif start < span.body_start and end > span.heading_start:
                return True
        return False

    def _on_insert_text(
        self, text_buffer: Gtk.TextBuffer, location: Gtk.TextIter, _text: str, _length: int
    ) -> None:
        if not self._loading_text and self._protected_heading_hit(location.get_offset(), None):
            GObject.signal_stop_emission_by_name(text_buffer, "insert-text")
            self.text_view.error_bell()

    def _on_delete_range(
        self, text_buffer: Gtk.TextBuffer, start: Gtk.TextIter, end: Gtk.TextIter
    ) -> None:
        if self._loading_text:
            return
        low, high = sorted((start.get_offset(), end.get_offset()))
        if low != high and self._protected_heading_hit(low, high):
            GObject.signal_stop_emission_by_name(text_buffer, "delete-range")
            self.text_view.error_bell()

    def _on_text_changed(self, text_buffer: Gtk.TextBuffer) -> None:
        if self._loading_text:
            return
        for span, page in zip(self._page_spans(), self.document.pages):
            page.text = text_buffer.get_text(
                text_buffer.get_iter_at_offset(span.body_start),
                text_buffer.get_iter_at_offset(span.body_end),
                True,
            )

    def _on_cursor_position_changed(
        self,
        text_buffer: Gtk.TextBuffer,
        _property: object,
    ) -> None:
        if self._loading_text:
            return
        location = self._caret_location()
        if location is None:
            return
        page_id, body_offset = location
        page = self.document.select(page_id)
        page.caret_offset = body_offset
        row = self.page_list.get_selected_row()
        if row is None or row.page_id != page_id:
            self._updating_page_list = True
            candidate = self.page_list.get_first_child()
            while candidate is not None:
                if getattr(candidate, "page_id", None) == page_id:
                    self.page_list.select_row(candidate)
                    break
                candidate = candidate.get_next_sibling()
            self._updating_page_list = False
            self._update_preview()
            self._update_action_states()

    def _remember_current_caret(self) -> None:
        location = self._caret_location()
        if location is None:
            return
        page = next((page for page in self.document.pages if page.id == location[0]), None)
        if page is not None:
            page.caret_offset = location[1]

    def _show_page(self, page: Page) -> None:
        self._place_caret(page.id, page.caret_offset)
        self._update_preview()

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
        self._rebuild_text()
        self._update_preview()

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
        self._rebuild_text()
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
        elif self._working_in_text:
            self._place_caret_at_page_start(self.document.selected_page_id)
            self.text_view.grab_focus()
        else:
            self._focus_selected_row()
        self._update_action_states()

    def _on_remove_last(
        self, _action: Gio.SimpleAction, _parameter: GLib.Variant | None
    ) -> None:
        self._remember_current_caret()
        previously_selected = self.document.selected_page_id
        removed = self.document.remove_last()
        if removed is None:
            return
        self._rebuild_page_list()
        self._show_selected_or_empty()
        if self.document.selected_page is None:
            self.scan_button.grab_focus()
        elif self._working_in_text:
            if removed.id == previously_selected:
                self._place_caret_at_page_start(self.document.selected_page_id)
            # Otherwise the rebuilt text already kept the caret where it was.
            self.text_view.grab_focus()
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
        has_page_image = has_page and bool(self.document.selected_page.original_image_path)
        has_images = bool(printable_pages(self.document.pages))
        self._actions["export-text"].set_enabled(has_pages)
        self._actions["save-png"].set_enabled(has_page_image)
        self._actions["print-page"].set_enabled(has_page_image)
        self._actions["export-pdf"].set_enabled(has_images)
        self._actions["print-document"].set_enabled(has_images)
        self._actions["remove-selected"].set_enabled(has_page)
        self._actions["remove-last"].set_enabled(has_pages)
        self._actions["clear-document"].set_enabled(has_pages)
        self._actions["rotate-left"].set_enabled(has_page)
        self._actions["rotate-right"].set_enabled(has_page)
        self._actions["open-image"].set_enabled(has_page_image)
        self._actions["orientation"].set_enabled(has_page)
        self._actions["orientation"].set_state(
            GLib.Variant.new_int32(self.document.selected_page.orientation if has_page else 0)
        )
        self._actions["import-pdf"].set_enabled(
            self.capabilities.pdf_import_available and not self._scan_in_progress
        )
        self._actions["next-page"].set_enabled(len(self.document.pages) > 1)
        self._actions["previous-page"].set_enabled(len(self.document.pages) > 1)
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
            page_label = _page_row_label(index, total)
            orientation_label = _page_row_description(page.orientation)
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
        self._update_preview()

    def _update_preview(self) -> None:
        """Show the selected original with its current orientation, never focusable."""

        page = self.document.selected_page
        if page is None or not page.original_image_path:
            self._preview_key = None
            self.preview.set_paintable(None)
            self.preview.set_alternative_text(None)
            return
        level = self.settings.background_whitening
        point = white_point(level)
        numbered = len(self.document.pages) > 1
        if numbered and point < 1.0:
            alternative_text = _(
                "Image of page {position}, orientation {degrees} degrees, "
                "background whitened ({level})"
            ).format(
                position=self.document.selected_index + 1,
                degrees=page.orientation,
                level=_whitening_name(level),
            )
        elif numbered:
            alternative_text = _(
                "Image of page {position}, orientation {degrees} degrees"
            ).format(position=self.document.selected_index + 1, degrees=page.orientation)
        elif point < 1.0:
            alternative_text = _(
                "Image of the page, orientation {degrees} degrees, "
                "background whitened ({level})"
            ).format(degrees=page.orientation, level=_whitening_name(level))
        else:
            alternative_text = _("Image of the page, orientation {degrees} degrees").format(
                degrees=page.orientation
            )
        self.preview.set_alternative_text(alternative_text)
        key = (page.id, page.original_image_path, page.orientation, point)
        if key == self._preview_key:
            return
        self._preview_key = key
        future = self.image_executor.submit(_preview_samples, replace(page), point)
        future.add_done_callback(
            lambda completed: GLib.idle_add(self._on_preview_ready, key, completed)
        )

    def _white_point(self) -> float:
        """Read the configured whitening on the main loop, never from a worker."""

        return white_point(self.settings.background_whitening)

    def refresh_preview(self) -> None:
        """Render the preview again after a setting changed what it shows."""

        self._preview_key = None
        self._update_preview()

    def _on_preview_ready(
        self,
        key: tuple[str, str, int, float],
        future: Future[tuple[int, int, int, bytes]],
    ) -> bool:
        if key != self._preview_key:
            return GLib.SOURCE_REMOVE
        try:
            width, height, channels, samples = future.result()
        except Exception:
            self.preview.set_paintable(None)
            return GLib.SOURCE_REMOVE
        memory_format = (
            Gdk.MemoryFormat.R8G8B8 if channels == 3 else Gdk.MemoryFormat.G8
        )
        self.preview.set_paintable(
            Gdk.MemoryTexture.new(
                width, height, memory_format, GLib.Bytes.new(samples), width * channels
            )
        )
        return GLib.SOURCE_REMOVE

    def _choose_destination(
        self,
        title: str,
        initial_name: str,
        filter_name: str,
        mime_type: str,
        chosen: Callable[[Gio.File], None],
    ) -> None:
        focus = self.get_focus()
        file_filter = Gtk.FileFilter()
        file_filter.set_name(filter_name)
        file_filter.add_mime_type(mime_type)
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(file_filter)
        dialog = Gtk.FileDialog()
        dialog.set_title(title)
        dialog.set_modal(True)
        dialog.set_initial_name(initial_name)
        dialog.set_filters(filters)
        dialog.set_default_filter(file_filter)

        def finished(file_dialog: Gtk.FileDialog, result: Gio.AsyncResult) -> None:
            try:
                destination = file_dialog.save_finish(result)
            except GLib.Error:
                destination = None
            self._restore_focus(focus)
            if destination is not None:
                chosen(destination)

        dialog.save(self, None, finished)

    def _restore_focus(self, widget: Gtk.Widget | None) -> None:
        if widget is not None and widget.get_root() is self and widget.is_sensitive():
            widget.grab_focus()

    def _write_file(
        self,
        destination: Gio.File,
        produce: Callable[[], Iterable[bytes]],
        success_message: str,
        failure_heading: str,
    ) -> None:
        name = destination.get_basename() or destination.get_uri()

        def write() -> None:
            stream = destination.replace(
                None, False, Gio.FileCreateFlags.REPLACE_DESTINATION, None
            )
            try:
                for chunk in produce():
                    stream.write_all(chunk, None)
            except BaseException:
                # Closing through a cancelled cancellable keeps any existing file.
                cancellable = Gio.Cancellable()
                cancellable.cancel()
                try:
                    stream.close(cancellable)
                except GLib.Error:
                    pass
                raise
            stream.close(None)

        def done(future: Future[None]) -> bool:
            try:
                future.result()
            except GLib.Error as error:
                self._show_export_error(failure_heading, error.message)
            except Exception as error:
                self._show_export_error(failure_heading, str(error))
            else:
                self.toast_overlay.add_toast(
                    Adw.Toast.new(success_message.format(name=name))
                )
            return GLib.SOURCE_REMOVE

        future = self.image_executor.submit(write)
        future.add_done_callback(lambda completed: GLib.idle_add(done, completed))

    def _show_export_error(self, heading: str, detail: str) -> None:
        dialog = Adw.AlertDialog()
        dialog.set_heading(heading)
        dialog.set_body(detail)
        dialog.add_response("close", _("Close"))
        dialog.set_default_response("close")
        dialog.set_close_response("close")
        dialog.present(self)

    def _selected_image_page(self) -> Page | None:
        page = self.document.selected_page
        return replace(page) if page is not None and page.original_image_path else None

    def _on_export_text(
        self, _action: Gio.SimpleAction, _parameter: GLib.Variant | None
    ) -> None:
        if not self.document.pages:
            return
        text = document_text(self.document.pages)
        self._choose_destination(
            _("Export Text"),
            _("document.txt"),
            _("Text files"),
            "text/plain",
            lambda destination: self._write_file(
                destination,
                lambda: (text.encode("utf-8"),),
                _("Text exported to {name}"),
                _("Text Export Failed"),
            ),
        )

    def _on_save_png(
        self, _action: Gio.SimpleAction, _parameter: GLib.Variant | None
    ) -> None:
        page = self._selected_image_page()
        if page is None:
            return
        point = self._white_point()
        self._choose_destination(
            _("Save Page as PNG"),
            _("page-{position}.png").format(position=self.document.selected_index + 1),
            _("PNG images"),
            "image/png",
            lambda destination: self._write_file(
                destination,
                lambda: (page_png(page, point),),
                _("Image saved to {name}"),
                _("Image Could Not Be Saved"),
            ),
        )

    def _on_export_pdf(
        self, _action: Gio.SimpleAction, _parameter: GLib.Variant | None
    ) -> None:
        pages = tuple(replace(page) for page in printable_pages(self.document.pages))
        if not pages:
            return
        point = self._white_point()
        self._choose_destination(
            _("Export Images as PDF"),
            _("document.pdf"),
            _("PDF documents"),
            "application/pdf",
            lambda destination: self._write_file(
                destination,
                lambda: pdf_chunks(pages, point),
                _("PDF exported to {name}"),
                _("PDF Export Failed"),
            ),
        )

    def _on_print_page(
        self, _action: Gio.SimpleAction, _parameter: GLib.Variant | None
    ) -> None:
        page = self._selected_image_page()
        if page is not None:
            self._print((page,), _("ScanOCR page"))

    def _on_print_document(
        self, _action: Gio.SimpleAction, _parameter: GLib.Variant | None
    ) -> None:
        pages = tuple(replace(page) for page in printable_pages(self.document.pages))
        if pages:
            self._print(pages, _("ScanOCR document"))

    def _on_open_image(
        self, _action: Gio.SimpleAction, _parameter: GLib.Variant | None
    ) -> None:
        page = self._selected_image_page()
        if page is None:
            return
        destination = self.pipeline.work_directory / f"{page.id}-{page.orientation}.png"
        point = self._white_point()

        def write() -> None:
            destination.write_bytes(page_png(page, point))

        def written(future: Future[None]) -> bool:
            try:
                future.result()
            except Exception as error:
                self._show_export_error(_("Image Could Not Be Opened"), str(error))
                return GLib.SOURCE_REMOVE
            launcher = Gtk.FileLauncher.new(Gio.File.new_for_path(str(destination)))
            launcher.launch(self, None, launched)
            return GLib.SOURCE_REMOVE

        def launched(launcher: Gtk.FileLauncher, result: Gio.AsyncResult) -> None:
            try:
                launcher.launch_finish(result)
            except GLib.Error as error:
                if not error.matches(Gtk.dialog_error_quark(), Gtk.DialogError.DISMISSED):
                    self._show_export_error(_("Image Could Not Be Opened"), error.message)

        future = self.image_executor.submit(write)
        future.add_done_callback(lambda completed: GLib.idle_add(written, completed))

    def _print(self, pages: tuple[Page, ...], job_name: str) -> None:
        focus = self.get_focus()
        configured = self.settings.printer
        point = self._white_point()

        def failed(detail: str) -> None:
            self._show_export_error(_("Printing Failed"), detail)

        def finished(printer: PagePrinter) -> None:
            if printer in self._printers:
                self._printers.remove(printer)
            self._restore_focus(focus)

        def start(printer_name: str) -> None:
            printer = PagePrinter(
                pages,
                self.image_executor,
                job_name,
                failed,
                finished,
                printer_name,
                white_point=point,
            )
            self._printers.append(printer)
            printer.run(self)

        if not configured:
            start("")
            return

        available: list[str] = []

        def found(name: str, _label: str) -> bool:
            available.append(name)
            return name == configured

        def discovered() -> None:
            self._printer_discoveries.remove(discovery)
            printer_name, unavailable = effective_printer(configured, available)
            if not unavailable:
                start(printer_name)
                return
            dialog = Adw.AlertDialog()
            dialog.set_heading(_("Default Printer Unavailable"))
            dialog.set_body(
                _(
                    "The default printer {printer} is not available. "
                    "Choose another printer in the print dialog."
                ).format(printer=configured)
            )
            dialog.add_response("cancel", _("Cancel"))
            dialog.add_response("continue", _("Continue"))
            dialog.set_default_response("continue")
            dialog.set_close_response("cancel")
            dialog.connect(
                "response",
                lambda _dialog, response: start("")
                if response == "continue"
                else self._restore_focus(focus),
            )
            dialog.present(self)

        discovery = PrinterDiscovery(found, discovered)
        self._printer_discoveries.append(discovery)


def _preview_samples(page: Page, point: float = 1.0) -> tuple[int, int, int, bytes]:
    image = oriented_image(page, point)
    channels, samples = to_display_samples(image)
    return image.width, image.height, channels, samples


def _page_row_label(position: int, total: int) -> str:
    """Name a page list row, omitting the number when there is a single page."""

    return _("Page {position}").format(position=position) if total > 1 else _("Page")


def _page_row_description(orientation: int) -> str:
    return _("Orientation: {degrees} degrees").format(degrees=orientation)


def _whitening_name(level: str) -> str:
    """Name a background whitening level, as the preference and Orca read it."""

    names = {
        "off": _("Off"),
        "light": _("Light"),
        "strong": _("Strong"),
    }
    return names.get(level, level)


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
        on_background_changed: Callable[[], None] | None = None,
    ) -> None:
        super().__init__()
        self.set_title(_("Preferences"))
        self.settings = settings
        self.executor = executor
        self._on_background_changed = on_background_changed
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

        image_group = Adw.PreferencesGroup()
        image_group.set_title(_("Images"))
        self.background_row = Adw.ComboRow()
        self.background_row.set_title(_("Background Whitening"))
        self.background_row.set_subtitle(
            _("Applies to the preview, saved images, PDF export, and printing")
        )
        self.background_row.set_model(
            Gtk.StringList.new([_whitening_name(level) for level in WHITENING_LEVELS])
        )
        configured_background = settings.background_whitening
        self.background_row.set_selected(
            WHITENING_LEVELS.index(configured_background)
            if configured_background in WHITENING_LEVELS
            else 0
        )
        self.background_row.connect("notify::selected", self._on_background_selected)
        image_group.add(self.background_row)
        page.add(image_group)

        printing_group = Adw.PreferencesGroup()
        printing_group.set_title(_("Printing"))
        self.printer_row = Adw.ComboRow()
        self.printer_row.set_title(_("Default Printer"))
        self._configured_printer = settings.printer
        self._printer_values = [""]
        printer_labels = [_("System Default")]
        if self._configured_printer:
            self._printer_values.append(self._configured_printer)
            printer_labels.append(self._configured_printer)
        self._printer_labels = Gtk.StringList.new(printer_labels)
        self._updating_printer = True
        self.printer_row.set_model(self._printer_labels)
        self.printer_row.set_selected(len(self._printer_values) - 1)
        self._updating_printer = False
        self.printer_row.set_subtitle(_("Searching for printers…"))
        self.printer_row.connect("notify::selected", self._on_printer_selected)
        printing_group.add(self.printer_row)
        page.add(printing_group)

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
        self._discovered_printers: list[str] = []
        self._printer_discovery = PrinterDiscovery(
            self._on_printer_found, self._on_printers_discovered
        )
        self.connect("closed", lambda _dialog: self._printer_discovery.stop())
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

    def _on_printer_found(self, name: str, label: str) -> bool:
        self._discovered_printers.append(name)
        if name in self._printer_values:
            if name == self._configured_printer:
                self._set_printer_label(self._printer_values.index(name), label)
            return False
        self._printer_values.append(name)
        self._printer_labels.append(label)
        return False

    def _on_printers_discovered(self) -> None:
        configured = self._configured_printer
        _printer, unavailable = effective_printer(configured, self._discovered_printers)
        if unavailable:
            self._set_printer_label(
                1, _("Unavailable printer: {printer}").format(printer=configured)
            )
            self.printer_row.set_subtitle(_("The default printer is not available"))
        elif not self._discovered_printers:
            self.printer_row.set_subtitle(_("No printers were found"))
        else:
            self.printer_row.set_subtitle("")

    def _set_printer_label(self, index: int, label: str) -> None:
        selected = self.printer_row.get_selected()
        self._updating_printer = True
        self._printer_labels.splice(index, 1, [label])
        self.printer_row.set_selected(selected)
        self._updating_printer = False

    def _on_printer_selected(self, row: Adw.ComboRow, _property: object) -> None:
        if self._updating_printer:
            return
        selected = row.get_selected()
        if selected != Gtk.INVALID_LIST_POSITION and selected < len(self._printer_values):
            self.settings.printer = self._printer_values[selected]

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
        except Exception as error:
            self.scanner_row.set_subtitle(
                _("Scanner options could not be read: {detail}").format(detail=str(error))
            )
            return GLib.SOURCE_REMOVE
        self.scanner_row.set_subtitle("")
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

    def _on_background_selected(self, row: Adw.ComboRow, _property: object) -> None:
        selected = row.get_selected()
        if selected == Gtk.INVALID_LIST_POSITION or selected >= len(WHITENING_LEVELS):
            return
        self.settings.background_whitening = WHITENING_LEVELS[selected]
        if self._on_background_changed is not None:
            self._on_background_changed()

    def _on_interface_selected(self, row: Adw.ComboRow, _property: object) -> None:
        selected = row.get_selected()
        if selected != Gtk.INVALID_LIST_POSITION:
            self.settings.interface_language = self._interface_languages[selected]


class ScanOCRApplication(Adw.Application):
    def __init__(self) -> None:
        super().__init__()
        self.set_application_id(APPLICATION_ID)
        # `scanocr document.pdf` imports the PDF, in the running instance if any.
        self.set_flags(Gio.ApplicationFlags.HANDLES_OPEN)
        self.page_ready: PageReadyEmitter | None = None
        self.settings: AppSettings | None = None
        self.capabilities: RuntimeCapabilities | None = None
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="scanocr")
        # Previews and exports must not wait behind a long scan.
        self.image_executor = ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="scanocr-image"
        )
        self._dependency_window: Adw.ApplicationWindow | None = None
        self._main_window: ScanOCRWindow | None = None
        self.interface_language = "en"

    def do_startup(self) -> None:
        Adw.Application.do_startup(self)
        GLib.set_application_name(APPLICATION_NAME)
        # Window managers without the desktop entry still show the packaged icon.
        Gtk.Window.set_default_icon_name(APPLICATION_ID)
        self.settings = AppSettings()
        language = effective_interface_language(
            self.settings.interface_language,
            available_interface_languages(),
        )
        set_interface_language(language)
        self.interface_language = language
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
        self.set_accels_for_action("win.export-text", ["<Control>s"])
        self.set_accels_for_action("win.save-png", ["<Control><Shift>s"])
        self.set_accels_for_action("win.export-pdf", ["<Control><Shift>e"])
        self.set_accels_for_action("win.print-page", ["<Control>p"])
        self.set_accels_for_action("win.print-document", ["<Control><Shift>p"])
        self.set_accels_for_action("win.import-pdf", ["<Control>o"])
        self.set_accels_for_action("win.next-page", ["<Control>Page_Down"])
        self.set_accels_for_action("win.previous-page", ["<Control>Page_Up"])
        self.set_accels_for_action("app.quit", ["<Control>q"])
        self.set_accels_for_action("app.shortcuts", ["<Control>question"])
        self.set_accels_for_action("app.help", ["F1"])

        preferences = Gio.SimpleAction.new("preferences", None)
        preferences.connect("activate", self._on_preferences)
        self.add_action(preferences)

        shortcuts = Gio.SimpleAction.new("shortcuts", None)
        shortcuts.connect("activate", self._on_shortcuts)
        self.add_action(shortcuts)

        help_action = Gio.SimpleAction.new("help", None)
        help_action.connect("activate", self._on_help)
        self.add_action(help_action)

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
        window = self._main_window
        dialog = PreferencesDialog(
            self.settings,
            self.capabilities,
            self.executor,
            None if window is None else window.refresh_preview,
        )
        dialog.present(self.get_active_window())

    def _on_help(
        self,
        _action: Gio.SimpleAction,
        _parameter: GLib.Variant | None,
    ) -> None:
        """Open the user guide for the interface language in the default browser."""

        window = self.get_active_window()
        guide = user_guide_path(self.interface_language)
        if guide is None:
            self._show_help_error(_("The user manual is not installed."), window)
            return

        def launched(launcher: Gtk.FileLauncher, result: Gio.AsyncResult) -> None:
            try:
                launcher.launch_finish(result)
            except GLib.Error as error:
                if not error.matches(Gtk.dialog_error_quark(), Gtk.DialogError.DISMISSED):
                    self._show_help_error(error.message, window)

        # A file launcher, not a URI launcher: the desktop portal refuses file:// URIs
        # but opens local files passed by descriptor with their default application.
        Gtk.FileLauncher.new(Gio.File.new_for_path(str(guide))).launch(window, None, launched)

    def _show_help_error(self, detail: str, window: Gtk.Window | None) -> None:
        dialog = Adw.AlertDialog()
        dialog.set_heading(_("User Manual Could Not Be Opened"))
        dialog.set_body(detail)
        dialog.add_response("close", _("Close"))
        dialog.set_default_response("close")
        dialog.set_close_response("close")
        dialog.present(window)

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
                "Import a PDF: Ctrl+O\n"
                "Open the main menu: F10\n"
                "Open the user manual: F1\n"
                "Switch between pages and text: F6\n"
                "Open selected page: Enter\n"
                "Move page: Alt+Up / Alt+Down\n"
                "Rotate page: Alt+Left / Alt+Right\n"
                "Remove selected page: Delete\n"
                "Export text: Ctrl+S\n"
                "Save page as PNG: Ctrl+Shift+S\n"
                "Export images as PDF: Ctrl+Shift+E\n"
                "Print page: Ctrl+P\n"
                "Print document: Ctrl+Shift+P\n"
                "Next page in the text: Ctrl+Page Down\n"
                "Previous page in the text: Ctrl+Page Up\n"
                "Cancel a running scan or import: Escape\n"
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
        if self._main_window is not None and self._main_window.get_visible():
            self._main_window.close()
        else:
            self.quit()

    def do_open(self, files: list[Gio.File], _n_files: int, _hint: str) -> None:
        self.do_activate()
        if self._main_window is None:
            return
        for pdf in files:
            self._main_window.import_pdf_file(pdf)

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
                self.image_executor,
            )
            self._main_window = window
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
        if self._main_window is not None:
            # quit() destroys windows without a close request, so save here too.
            self._main_window.save_window_state()
            self._main_window.shutdown_work()
        self.executor.shutdown(wait=False, cancel_futures=True)
        self.image_executor.shutdown(wait=False, cancel_futures=True)
        if self.page_ready is not None:
            self.page_ready.close()
            self.page_ready = None
        Adw.Application.do_shutdown(self)


def main() -> int:
    GLib.set_prgname(APPLICATION_NAME)
    return ScanOCRApplication().run(sys.argv)
