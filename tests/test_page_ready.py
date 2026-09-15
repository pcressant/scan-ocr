import unittest

try:
    from gi.repository import Gio, GLib

    from scanocr.page_ready import INTERFACE_NAME, OBJECT_PATH, PageReadyEmitter
except ImportError:
    Gio = None


class FakeConnection:
    def __init__(self):
        self.signals = []
        self.interface = None

    def register_object(self, path, interface_info):
        self.interface = (path, interface_info)
        return 7

    def emit_signal(self, destination, path, interface, name, parameters):
        self.signals.append((destination, path, interface, name, parameters))

    def unregister_object(self, registration_id):
        self.unregistered = registration_id


@unittest.skipIf(Gio is None, "PyGObject is not installed")
class PageReadyTests(unittest.TestCase):
    def test_signal_carries_page_id_and_start_offset(self):
        connection = FakeConnection()
        emitter = PageReadyEmitter(connection)

        path, interface_info = connection.interface
        self.assertEqual(path, OBJECT_PATH)
        signal = interface_info.lookup_signal("PageReady")
        self.assertEqual([(arg.name, arg.signature) for arg in signal.args],
                         [("page_id", "s"), ("offset", "i")])

        emitter.emit("page-2", 38)
        (_destination, signal_path, interface, name, parameters), = connection.signals
        self.assertEqual((signal_path, interface, name), (OBJECT_PATH, INTERFACE_NAME, "PageReady"))
        self.assertEqual(parameters.get_type_string(), "(si)")
        self.assertEqual(parameters.unpack(), ("page-2", 38))

        emitter.close()
        self.assertEqual(connection.unregistered, 7)


if __name__ == "__main__":
    unittest.main()
