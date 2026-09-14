"""GTK printing of oriented page images at their scanned physical size."""

from __future__ import annotations

from concurrent.futures import Executor, Future
import sys
from typing import Callable, Sequence

import gi

gi.require_version("Gtk", "4.0")
gi.require_foreign("cairo")
import cairo
from gi.repository import GLib, Gtk

from .export import oriented_image, page_resolution
from .model import Page
from .pnm import to_display_samples

# Byte offsets of blue, green, and red in a native-endian cairo RGB24 pixel.
_BGR_OFFSETS = (0, 1, 2) if sys.byteorder == "little" else (3, 2, 1)


def cairo_rgb24(page: Page) -> tuple[bytearray, int, int, int]:
    """Return ``(data, width, height, stride)`` of the oriented page image."""

    image = oriented_image(page)
    channels, samples = to_display_samples(image)
    stride = cairo.ImageSurface.format_stride_for_width(cairo.FORMAT_RGB24, image.width)
    if stride != image.width * 4:
        raise ValueError("Unexpected cairo image stride")
    data = bytearray(stride * image.height)
    blue, green, red = _BGR_OFFSETS
    if channels == 1:
        data[blue::4] = samples
        data[green::4] = samples
        data[red::4] = samples
    else:
        data[blue::4] = samples[2::3]
        data[green::4] = samples[1::3]
        data[red::4] = samples[0::3]
    return data, image.width, image.height, stride


class PagePrinter:
    """One asynchronous print operation; page images are prepared off the main loop."""

    def __init__(
        self,
        pages: Sequence[Page],
        executor: Executor,
        job_name: str,
        on_error: Callable[[str], None],
        on_done: Callable[[PagePrinter], None],
    ) -> None:
        self._pages = tuple(pages)
        self._executor = executor
        self._on_error = on_error
        self._on_done = on_done
        self._failed = False
        self._finished = False
        self.operation = Gtk.PrintOperation()
        self.operation.set_job_name(job_name)
        self.operation.set_n_pages(len(self._pages))
        self.operation.set_unit(Gtk.Unit.POINTS)
        self.operation.set_use_full_page(True)
        self.operation.set_allow_async(True)
        self.operation.connect("draw-page", self._on_draw_page)
        self.operation.connect("done", self._on_operation_done)

    def run(self, parent: Gtk.Window) -> None:
        try:
            result = self.operation.run(Gtk.PrintOperationAction.PRINT_DIALOG, parent)
        except GLib.Error as error:
            self._failed = True
            self._on_error(error.message)
            self._on_operation_done(self.operation, Gtk.PrintOperationResult.ERROR)
            return
        if result != Gtk.PrintOperationResult.IN_PROGRESS:
            self._on_operation_done(self.operation, result)

    def _on_draw_page(
        self,
        operation: Gtk.PrintOperation,
        context: Gtk.PrintContext,
        page_number: int,
    ) -> None:
        operation.set_defer_drawing()
        page = self._pages[page_number]
        future = self._executor.submit(cairo_rgb24, page)
        future.add_done_callback(
            lambda completed: GLib.idle_add(
                self._finish_page, operation, context, page, completed
            )
        )

    def _finish_page(
        self,
        operation: Gtk.PrintOperation,
        context: Gtk.PrintContext,
        page: Page,
        future: Future[tuple[bytearray, int, int, int]],
    ) -> bool:
        try:
            data, width, height, stride = future.result()
            surface = cairo.ImageSurface.create_for_data(
                data, cairo.FORMAT_RGB24, width, height, stride
            )
            scale = 72 / page_resolution(page)
            # Keep the physical size; only shrink an image larger than the paper.
            fit = min(
                1.0,
                context.get_width() / (width * scale),
                context.get_height() / (height * scale),
            )
            cr = context.get_cairo_context()
            cr.save()
            cr.scale(scale * fit, scale * fit)
            cr.set_source_surface(surface, 0, 0)
            cr.get_source().set_filter(cairo.FILTER_GOOD)
            cr.paint()
            cr.restore()
        except Exception as error:
            if not self._failed:
                self._failed = True
                self._on_error(str(error))
            operation.cancel()
        operation.draw_page_finish()
        return GLib.SOURCE_REMOVE

    def _on_operation_done(
        self,
        operation: Gtk.PrintOperation,
        result: Gtk.PrintOperationResult,
    ) -> None:
        if self._finished:
            return
        self._finished = True
        if result == Gtk.PrintOperationResult.ERROR and not self._failed:
            try:
                operation.get_error()
            except GLib.Error as error:
                self._on_error(error.message)
        self._on_done(self)
