"""Optional Orca integration for ScanOCR."""

from __future__ import annotations

import gi

gi.require_version("Atspi", "2.0")
gi.require_version("Gio", "2.0")
from gi.repository import Atspi, Gio, GLib

from orca.extension import Extension, get_translation

_translation = get_translation(__file__)
_ = _translation.gettext

_APPLICATION_BUS_NAME = "io.github.pcressant.ScanOCR"
_APPLICATION_NAME = "ScanOCR"
_WINDOW_NAME = "ScanOCR"
_OBJECT_PATH = "/io/github/pcressant/ScanOCR/PageEvents"
_INTERFACE_NAME = "io.github.pcressant.ScanOCR.PageEvents"
_RETRY_INTERVAL_MS = 50
_MAX_RETRIES = 20


class ScanOCRIntegration(Extension):
    """Starts native Orca Say All after verifying a new ScanOCR page."""

    GROUP_LABEL = _("ScanOCR Integration")
    DESCRIPTION = _("Reads a newly scanned ScanOCR page with Orca Say All.")
    VERSION = "0.4"

    def __init__(self) -> None:
        self._bus: Gio.DBusConnection | None = None
        self._subscription_id = 0
        self._retry_source_id = 0
        self._pending_page_id: str | None = None
        self._pending_offset = 0
        self._retries_remaining = 0
        super().__init__()

    def on_ready(self) -> None:
        self._subscribe()

    def on_enabled(self) -> None:
        self._subscribe()

    def on_disabled(self) -> None:
        self._unsubscribe()

    def on_shutdown(self) -> None:
        self._unsubscribe()

    def _subscribe(self) -> None:
        if self._subscription_id:
            return
        self._bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self._subscription_id = self._bus.signal_subscribe(
            _APPLICATION_BUS_NAME,
            _INTERFACE_NAME,
            "PageReady",
            _OBJECT_PATH,
            None,
            Gio.DBusSignalFlags.NONE,
            self._on_page_ready,
        )

    def _unsubscribe(self) -> None:
        self._cancel_retry()
        if self._bus is not None and self._subscription_id:
            self._bus.signal_unsubscribe(self._subscription_id)
        self._subscription_id = 0
        self._bus = None

    def _on_page_ready(
        self,
        _connection: Gio.DBusConnection,
        _sender_name: str,
        _object_path: str,
        _interface_name: str,
        _signal_name: str,
        parameters: GLib.Variant,
    ) -> None:
        values = parameters.unpack()
        page_id = values[0]
        # The caret offset where the new page starts; older ScanOCR versions sent none.
        offset = values[1] if len(values) > 1 else 0
        self._cancel_retry()
        self._pending_page_id = page_id
        self._pending_offset = offset
        self._retries_remaining = _MAX_RETRIES
        if self._try_say_all():
            return
        self._retry_source_id = GLib.timeout_add(_RETRY_INTERVAL_MS, self._retry)

    def _retry(self) -> bool:
        if self._try_say_all():
            self._retry_source_id = 0
            return GLib.SOURCE_REMOVE

        self._retries_remaining -= 1
        if self._retries_remaining > 0:
            return GLib.SOURCE_CONTINUE

        page_id = self._pending_page_id
        self._pending_page_id = None
        self._retry_source_id = 0
        print(
            _("ScanOCR page {page_id} was not read because focus or caret verification failed.").format(
                page_id=page_id
            )
        )
        return GLib.SOURCE_REMOVE

    def _cancel_retry(self) -> None:
        if self._retry_source_id:
            GLib.source_remove(self._retry_source_id)
        self._retry_source_id = 0
        self._pending_page_id = None
        self._retries_remaining = 0

    def _try_say_all(self) -> bool:
        if self._pending_page_id is None:
            return False
        obj = self._get_ready_text_object()
        if obj is None:
            return False
        from orca import (  # Imported lazily to avoid extension-loader cycles.
            say_all_presenter,
            script_manager,
        )

        manager = script_manager.get_manager()
        script = manager.get_active_script()
        if script is None:
            script = manager.get_default_script()
        if not say_all_presenter.get_presenter().say_all(
            script=script,
            event=None,
            notify_user=False,
            obj=obj,
            offset=self._pending_offset,
        ):
            return False
        self._pending_page_id = None
        return True

    def _get_ready_text_object(self) -> Atspi.Accessible | None:
        window = self.controller.get_active_window_internal()
        obj = self.controller.get_current_object_internal()
        if window is None or obj is None:
            return None

        try:
            application = Atspi.Accessible.get_application(obj)
            window_application = Atspi.Accessible.get_application(window)
            if application is None or window_application is None:
                return None
            if Atspi.Accessible.get_name(application) != _APPLICATION_NAME:
                return None
            if application != window_application:
                return None
            if Atspi.Accessible.get_name(window) != _WINDOW_NAME:
                return None
            if not self._is_descendant_of(obj, window):
                return None
            if Atspi.Accessible.get_role(obj) != Atspi.Role.TEXT:
                return None
            states = Atspi.Accessible.get_state_set(obj)
            if not states.contains(Atspi.StateType.FOCUSED):
                return None
            if Atspi.Text.get_caret_offset(obj) != self._pending_offset:
                return None
            return obj
        except Exception:  # Accessible objects can disappear between individual AT-SPI calls.
            return None

    @staticmethod
    def _is_descendant_of(obj: Atspi.Accessible, ancestor: Atspi.Accessible) -> bool:
        current = obj
        while current is not None:
            if current == ancestor:
                return True
            current = Atspi.Accessible.get_parent(current)
        return False
