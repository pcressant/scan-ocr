"""D-Bus signal emitted when a newly scanned page is ready for reading."""

from __future__ import annotations

from gi.repository import Gio, GLib

OBJECT_PATH = "/org/scanocr/ScanOCR/PageEvents"
INTERFACE_NAME = "org.scanocr.ScanOCR.PageEvents"

_INTERFACE_XML = f"""
<node>
  <interface name="{INTERFACE_NAME}">
    <signal name="PageReady">
      <arg name="page_id" type="s"/>
    </signal>
  </interface>
</node>
"""


class PageReadyEmitter:
    """Owns the application-side PageReady D-Bus interface."""

    def __init__(self, connection: Gio.DBusConnection) -> None:
        self._connection = connection
        node_info = Gio.DBusNodeInfo.new_for_xml(_INTERFACE_XML)
        interface_info = node_info.lookup_interface(INTERFACE_NAME)
        self._registration_id = connection.register_object(OBJECT_PATH, interface_info)

    def emit(self, page_id: str) -> bool:
        self._connection.emit_signal(
            None,
            OBJECT_PATH,
            INTERFACE_NAME,
            "PageReady",
            GLib.Variant("(s)", (page_id,)),
        )
        return GLib.SOURCE_REMOVE

    def close(self) -> None:
        if self._registration_id:
            self._connection.unregister_object(self._registration_id)
            self._registration_id = 0
