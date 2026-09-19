"""The Orca extension and the application must agree on the PageReady contract.

The extension cannot be imported here: it starts with ``from orca.extension
import Extension``, which only resolves inside a running Orca. Its module-level
constants are therefore read from the source with ``ast``.
"""

import ast
from pathlib import Path
import unittest

from scanocr import APPLICATION_ID, APPLICATION_NAME
from scanocr import page_ready
from scanocr.page_ready import INTERFACE_NAME, OBJECT_PATH

EXTENSION = Path(__file__).resolve().parent.parent / "orca-extension" / "scanocr" / "__init__.py"


def extension_module() -> ast.Module:
    return ast.parse(EXTENSION.read_text(encoding="utf-8"), filename=str(EXTENSION))


def string_constants(module: ast.Module) -> dict[str, str]:
    values = {}
    for node in module.body:
        if not isinstance(node, ast.Assign):
            continue
        if not isinstance(node.value, ast.Constant) or not isinstance(node.value.value, str):
            continue
        for target in node.targets:
            if isinstance(target, ast.Name):
                values[target.id] = node.value.value
    return values


class OrcaContractTests(unittest.TestCase):
    def setUp(self):
        self.constants = string_constants(extension_module())

    def test_the_extension_subscribes_to_the_exported_signal(self):
        self.assertEqual(self.constants["_OBJECT_PATH"], OBJECT_PATH)
        self.assertEqual(self.constants["_INTERFACE_NAME"], INTERFACE_NAME)
        self.assertEqual(self.constants["_APPLICATION_BUS_NAME"], APPLICATION_ID)

    def test_the_extension_recognizes_the_application_and_window_names(self):
        self.assertEqual(self.constants["_APPLICATION_NAME"], APPLICATION_NAME)
        self.assertEqual(self.constants["_WINDOW_NAME"], APPLICATION_NAME)

    def test_both_sides_name_the_signal_identically(self):
        module = extension_module()
        subscribed = {
            node.value
            for node in ast.walk(module)
            if isinstance(node, ast.Constant) and node.value == "PageReady"
        }
        self.assertEqual(subscribed, {"PageReady"})
        self.assertIn('name="PageReady"', Path(page_ready.__file__).read_text())

    def test_the_extension_verifies_the_offset_before_reading(self):
        source = EXTENSION.read_text(encoding="utf-8")
        # Say All must start at the announced offset, never at the cached caret.
        self.assertIn("offset=self._pending_offset", source)
        self.assertIn("get_caret_offset(obj) != self._pending_offset", source)

    def test_the_retry_budget_stays_bounded(self):
        module = extension_module()
        numbers = {
            target.id: node.value.value
            for node in module.body
            if isinstance(node, ast.Assign)
            and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, int)
            for target in node.targets
            if isinstance(target, ast.Name)
        }
        self.assertGreater(numbers["_RETRY_INTERVAL_MS"], 0)
        self.assertGreater(numbers["_MAX_RETRIES"], 0)
        self.assertLessEqual(numbers["_RETRY_INTERVAL_MS"] * numbers["_MAX_RETRIES"], 5000)


if __name__ == "__main__":
    unittest.main()
